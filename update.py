#!/usr/bin/env python3
"""Fetch an atomic, private RESURS (resursstore.com) dashboard snapshot. No credentials in HTML."""
import calendar,csv,datetime as dt,fcntl,html,io,json,os,time,uuid
from pathlib import Path
from decimal import Decimal
import requests

ROOT=Path(__file__).resolve().parent
def metrika(cfg,a,b,dimensions=None,site=False):
    q=dict(ids=90348201,date1=str(a),date2=str(b),metrics='ym:s:visits,ym:s:ecommerceRevenue,ym:s:goal297400586users,ym:s:goal3090348201reaches',accuracy='full',currency='RUB',limit=100000)
    if site:q['metrics']+=',ym:s:bounceRate,ym:s:pageDepth,ym:s:avgVisitDurationSeconds'
    if not site:q['filters']="ym:s:automaticAdvEngine=='ya_direct'"
    if dimensions:q['dimensions']=dimensions
    for attempt in range(4):
        r=requests.get('https://api-metrika.yandex.net/stat/v1/data',params=q,headers={'Authorization':'OAuth '+cfg['metrika']},timeout=90)
        if r.status_code==200:break
        if r.status_code in (401,403) or attempt==3:raise RuntimeError('Metrika HTTP '+str(r.status_code)+': '+r.text[:800])
        time.sleep(5*(attempt+1))
    v=r.json()
    if v.get('sampled') or v.get('total_rows',0)>len(v.get('data',[])):raise RuntimeError('Incomplete Metrika report')
    return v

def direct(cfg,a,b,segment='Date'):
    body={'params':{'SelectionCriteria':{'DateFrom':str(a),'DateTo':str(b)},'FieldNames':[segment,'Impressions','Clicks','Cost'],'ReportName':'Resurs_'+uuid.uuid4().hex,'ReportType':'ACCOUNT_PERFORMANCE_REPORT','DateRangeType':'CUSTOM_DATE','Format':'TSV','IncludeVAT':'YES','IncludeDiscount':'NO'}}
    headers={'Authorization':'Bearer '+cfg['direct'],'Accept-Language':'ru','processingMode':'auto','returnMoneyInMicros':'false','skipReportHeader':'true','skipReportSummary':'true'}
    if cfg.get('client_login'):headers['Client-Login']=cfg['client_login']
    for _ in range(90):
        r=requests.post('https://api.direct.yandex.com/json/v5/reports',json=body,headers=headers,timeout=90)
        if r.status_code==200:
            rows=list(csv.DictReader(io.StringIO(r.text),delimiter='\t'))
            for row in rows:
                for k in ['Impressions','Clicks','Cost']:row[k]=float(Decimal(row[k]))
            return rows
        if r.status_code not in (201,202):raise RuntimeError('Direct HTTP '+str(r.status_code)+': '+r.text[:800])
        time.sleep(min(30,max(1,int(r.headers.get('retryIn',5)))))
    raise RuntimeError('Direct report timed out')

def e(x):return html.escape(str(x),quote=True)
def n(x,money=False):return f'{x:,.0f}'.replace(',',' ')+(' ₽' if money else '')
def delta(a,b):return f'{(b/a-1)*100:+.1f}%'.replace('.',',') if a else '—'
def table(headers,rows,total=None):
    def row(vals,tag='td'):return '<tr>'+''.join(f'<{tag}>{e(v)}</{tag}>' for v in vals)+'</tr>'
    return '<div class="table-wrap"><table><thead>'+row(headers,'th')+'</thead><tbody>'+''.join(row(r) for r in rows)+'</tbody>'+('<tfoot>'+row(total)+'</tfoot>' if total else '')+'</table></div>'
def bars(title,items,money=False):
    mx=max([v for _,v in items]+[1])
    return '<section class="trend-card"><h3>'+e(title)+'</h3>'+''.join('<div class="daily-line"><span>'+e(k)+'</span><span class="trend-track"><i class="year-26" style="width:'+str(max(0,v/mx*100))+'%"></i></span><b>'+n(v,money)+'</b></div>' for k,v in items)+'</section>'
def totals(rows,a,b):return [sum(r[k] for r in rows if str(a)<=r['Date']<=str(b)) for k in ['Cost','Impressions','Clicks']]
def period(a,b):return a.strftime('%d.%m')+'–'+b.strftime('%d.%m.%Y')
MONTHS=['Январь','Февраль','Март','Апрель','Май','Июнь','Июль','Август','Сентябрь','Октябрь','Ноябрь','Декабрь']
def pct(a,b):return f'{a/b*100:.2f}%'.replace('.',',') if b else '—'
def rub2(a,b):return f'{a/b:,.2f}'.replace(',',' ').replace('.',',')+' ₽' if b else '—'
def rub0(a,b):return n(a/b,True) if b else '—'
def week_cells(v):
    cost,imp,clk,carts,buys=v[0],v[1],v[2],v[5],v[6]
    return [n(imp),n(clk),pct(clk,imp),rub2(cost,clk),n(cost,True),n(carts),pct(carts,clk),rub0(cost,carts),n(buys),pct(buys,carts),rub0(cost,buys)]
def weekly(cfg,daily,start,end,total):
    # Месяц → недели пн–вс, обрезанные по границам месяца и периода отчёта (как в сводной Excel).
    months={};d=start
    while d<=end:
        last=dt.date(d.year,d.month,calendar.monthrange(d.year,d.month)[1])
        b=min(d+dt.timedelta(days=6-d.weekday()),last,end)
        months.setdefault((d.year,d.month),[]).append((d,b));d=b+dt.timedelta(days=1)
    stats=lambda a,b:totals(daily,a,b)+metrika(cfg,a,b)['totals']
    head=['Период','Показы','Клики','CTR','CPC','Расход с НДС','Перешли в корзину · люди','CR в корзину','Стоимость перехода в корзину','Покупки','CR покупки из корзины','CPA']
    toggles='';css='';body=''
    for (y,m),weeks in months.items():
        cid=f'wk{y}{m:02d}'
        toggles+='<input type="checkbox" id="'+cid+'" class="wk-toggle" hidden>'
        css+='#'+cid+':checked~.table-wrap .'+cid+'-w{display:none}#'+cid+':checked~.table-wrap .'+cid+'-m .tog::before{content:"⊞"}'
        body+='<tr class="wk-month '+cid+'-m"><td><label for="'+cid+'"><span class="tog"></span> '+MONTHS[m-1]+' '+str(y)+'</label></td>'+''.join('<td>'+e(c)+'</td>' for c in week_cells(stats(weeks[0][0],weeks[-1][1])))+'</tr>'
        for a,b in weeks:
            body+='<tr class="wk-week '+cid+'-w"><td>'+e(a.strftime('%d.%m.%Y')+' - '+b.strftime('%d.%m.%Y'))+'</td>'+''.join('<td>'+e(c)+'</td>' for c in week_cells(stats(a,b)))+'</tr>'
    foot='<tr><td>Общий итог</td>'+''.join('<td>'+e(c)+'</td>' for c in week_cells(total))+'</tr>'
    html_='<div class="wk">'+toggles+'<div class="table-wrap"><table class="wk-table"><thead><tr>'+''.join('<th>'+e(h)+'</th>' for h in head)+'</tr></thead><tbody>'+body+'</tbody><tfoot>'+foot+'</tfoot></table></div></div>'
    return html_,css
def render(cfg):
    today=dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date(); end=today-dt.timedelta(days=1)
    start=dt.date(2026,11,20)  # запуск рекламы РЕСУРС
    daily=direct(cfg,min(start,end-dt.timedelta(days=13)),end)
    met=metrika(cfg,start,end,'ym:s:date')
    by_date={r['dimensions'][0]['name']:r['metrics'] for r in met['data']}
    wa=end-dt.timedelta(days=6); pa=wa-dt.timedelta(days=7); pe=wa-dt.timedelta(days=1)
    last=totals(daily,wa,end)+metrika(cfg,wa,end)['totals']; old=totals(daily,pa,pe)+metrika(cfg,pa,pe)['totals']
    metrics=[('Расход с НДС',True),('Показы',False),('Клики',False),('Визиты',False),('Доход',True),('Перешли в корзину · люди',False),('Покупки',False)]
    s='<h1>РЕСУРС · resursstore.com</h1><p class="sub">Обновлено '+today.strftime('%d.%m.%Y')+' · данные по '+end.strftime('%d.%m.%Y')+'</p><h2>Итого · контекст за 7 дней</h2><p class="sub">'+period(wa,end)+' · сравнение с '+period(pa,pe)+'</p><div class="kpi-grid">'
    for (label,money),a,b in zip(metrics,old,last):s+='<div class="kpi"><div class="kpi-label">'+label+'</div><div class="kpi-value">'+n(b,money)+'</div><div class="kpi-delta">'+delta(a,b)+'</div></div>'
    s+='</div>'
    if last[5]==0:s+='<p class="sub">Корзины: цель «Корзина» не зарегистрировала посетителей за эти 7 дней. Требуется проверить настройку цели.</p>'
    s+='<h2>Контекст · ежедневная динамика</h2><p class="sub">'+period(start,end)+'</p>'
    days=[]
    for i in range((end-start).days+1):
        d=start+dt.timedelta(days=i); dr=totals(daily,d,d); mr=by_date.get(str(d),[0,0,0,0]); days.append((d,dr,mr))
    s+='<div class="trend-grid">'+bars('Расход с НДС',[(d.strftime('%d.%m'),dr[0]) for d,dr,mr in days],True)+bars('Перешли в корзину · люди',[(d.strftime('%d.%m'),mr[2]) for d,dr,mr in days])+'</div>'
    total_m=met['totals']; total_d=totals(daily,start,end)
    site=metrika(cfg,start,end,'ym:s:date',True); site_by={r['dimensions'][0]['name']:r['metrics'] for r in site['data']}; total_s=site['totals']
    def share(a,b):return f'{a/b*100:.0f}%' if b else '—'
    drows=[]
    for d,dr,mr in days:
        sr=site_by.get(str(d),[0]*7)
        drows.append([d.strftime('%d.%m'),n(dr[0],True),n(dr[1]),n(dr[2]),n(mr[0]),n(mr[2]),n(mr[3]),n(mr[1],True),n(sr[0]),share(mr[0],sr[0]),n(sr[3]),n(sr[1],True)])
    dfoot=['Итого',n(total_d[0],True),n(total_d[1]),n(total_d[2]),n(total_m[0]),n(total_m[2]),n(total_m[3]),n(total_m[1],True),n(total_s[0]),share(total_m[0],total_s[0]),n(total_s[3]),n(total_s[1],True)]
    s+='<div class="daily-tbl">'+table(['Дата','Расход с НДС','Показы','Клики','Визиты · контекст','Перешли в корзину · люди','Покупки · контекст','Доход · контекст','Визиты · весь сайт','Доля контекста в визитах','Покупки · весь сайт','Доход · весь сайт'],drows,dfoot)+'</div><p class="sub">Голубые колонки — весь сайт, все источники. Контекст — по автоматической атрибуции.</p>'
    wk_html,wk_css=weekly(cfg,daily,start,end,total_d+total_m)
    s+='<h2>Контекст · по неделям</h2><p class="sub">'+period(start,end)+' · недели пн–вс внутри месяца · нажмите на месяц, чтобы свернуть или развернуть</p>'+wk_html
    for field,title in [('LocationOfPresenceName','Гео · местонахождение'),('Device','Устройства')]:
        data=direct(cfg,start,end,field);data.sort(key=lambda r:r['Cost'],reverse=True)
        names={'DESKTOP':'Компьютеры','MOBILE':'Телефоны','TABLET':'Планшеты','SMART_TV':'Телевизоры'}
        items=[(names.get(r[field],r[field]),r) for r in data[:10]]
        if len(data)>10:items.append(('Остальные', {k:sum(r[k] for r in data[10:]) for k in ['Cost','Impressions','Clicks']}))
        s+='<h2>'+title+'</h2><p class="sub">Накопительно · '+period(start,end)+'</p>'+bars('Расход с НДС',[(k,r['Cost']) for k,r in items],True)+table([title,'Расход с НДС','Показы','Клики'],[[k,n(r['Cost'],True),n(r['Impressions']),n(r['Clicks'])] for k,r in items],['Итого']+[n(sum(r[k] for r in data),k=='Cost') for k in ['Cost','Impressions','Clicks']])
    s+='<h2>Весь сайт · год к году</h2><p class="sub">Все источники · одинаковые даты обоих лет</p>'
    years=[]
    for year in [end.year-1,end.year]:
        cutoff=dt.date(year,end.month,min(end.day,calendar.monthrange(year,end.month)[1]))
        result=metrika(cfg,dt.date(year,1,1),cutoff,'ym:s:month',True)
        months={int(r['dimensions'][0]['name'][-2:]):r['metrics'] for r in result['data']}
        years.append((months,result['totals']))
    month_names=MONTHS
    rows=[]
    for m in range(1,end.month+1):
        x=years[0][0].get(m,[0]*7); y=years[1][0].get(m,[0]*7)
        rows.append([month_names[m-1]+(f' · 1–{end.day}' if m==end.month else ''),n(x[0]),n(y[0]),delta(x[0],y[0]),n(x[1],True),n(y[1],True),delta(x[1],y[1])])
    x=years[0][1];y=years[1][1]
    s+='<div class="trend-grid">'
    for title,metric,money in [('Визиты',0,False),('Доход',1,True),('Перешли в корзину · люди',2,False)]:
        mx=max([v[metric] for months,_ in years for v in months.values()]+[1])
        s+='<section class="trend-card"><h3>'+title+'</h3><p class="sub">Серый — '+str(end.year-1)+' · синий — '+str(end.year)+'</p>'
        for m in range(1,end.month+1):
            s+='<div class="trend-month"><strong>'+month_names[m-1]+'</strong><div>'
            for i,(months,_) in enumerate(years):
                value=months.get(m,[0]*7)[metric]
                s+='<div class="trend-line"><span class="trend-track"><i class="year-'+('25' if i==0 else '26')+'" style="width:'+str(value/mx*100)+'%"></i></span><span>'+n(value,money)+'</span></div>'
            s+='</div></div>'
        s+='</section>'
    s+='</div>'
    s+=table(['Месяц','Визиты '+str(end.year-1),'Визиты '+str(end.year),'Изменение','Доход '+str(end.year-1),'Доход '+str(end.year),'Изменение'],rows,['Итого',n(x[0]),n(y[0]),delta(x[0],y[0]),n(x[1],True),n(y[1],True),delta(x[1],y[1])])
    def pp(a,b):return f'{b-a:+.1f} п.п.'.replace('.',',',1) if a or b else '—'
    def pc1(v):return f'{v:.1f}%'.replace('.',',')
    def dep(v):return f'{v:.2f}'.replace('.',',')
    def dur(v):v=int(round(v));return f'{v//60}:{v%60:02d}'
    def beh(name,x,y):return [name,n(x[2]),n(y[2]),delta(x[2],y[2]),pc1(x[4]),pc1(y[4]),pp(x[4],y[4]),dep(x[5]),dep(y[5]),delta(x[5],y[5]),dur(x[6]),dur(y[6]),delta(x[6],y[6])]
    brows=[beh(MONTHS[m-1]+(f' · 1–{end.day}' if m==end.month else ''),years[0][0].get(m,[0]*7),years[1][0].get(m,[0]*7)) for m in range(1,end.month+1)]
    y0,y1=str(end.year-1),str(end.year)
    s+='<h3 style="margin:22px 0 8px;font-size:14px">Корзины и поведение на сайте</h3><p class="sub">Все источники · отказы — доля визитов, разница в процентных пунктах · время — среднее на визит, мин:сек</p>'
    s+=table(['Месяц','Корзина · люди '+y0,'Корзина · люди '+y1,'Изменение','Отказы '+y0,'Отказы '+y1,'Изменение','Глубина '+y0,'Глубина '+y1,'Изменение','Время '+y0,'Время '+y1,'Изменение'],brows,beh('Итого',x,y))
    s+='<details class="method"><summary>Источники и методика</summary><p>Расход с НДС, показы, клики, гео и устройства — API Директа. Визиты, доход электронной коммерции, посетители по цели «Корзина» (ID 297400586) и достижения цели «Ecommerce: покупка» (ID 3090348201) — API Метрики, счётчик 90348201, без семплирования. Контекст — источник «Директ» по автоматической атрибуции (как в отчётах Директа). Люди в итогах считаются за весь период: сумма дневных значений может отличаться. Ноль по корзинам означает отсутствие данных по этой цели, а не подтверждённое отсутствие корзин. Блок «год к году»: отказы, глубина просмотра и время на сайте — средние значения Метрики за месяц по всем источникам. Данные CRM в этот отчёт автоматически не поступают.</p></details>'
    css=(ROOT/'style.txt').read_text().replace('</style>','')
    css+=' .kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}.kpi{background:white;padding:20px;border-radius:12px}.kpi-value{font-size:26px;font-weight:650;margin:10px 0}.kpi-label,.kpi-delta{font-size:12px;color:#6b6a65}td:first-child,th:first-child{text-align:left}tfoot{font-weight:700;background:#e9e7dd}.table-wrap{overflow:auto}body{max-width:1400px;margin:auto}@media(max-width:600px){body{padding:12px}.trend-grid{grid-template-columns:1fr}}'
    css+=' .wk-month td{font-weight:700;background:#e9edf3}.wk-month label{cursor:pointer;user-select:none;display:block}.tog::before{content:"⊟";display:inline-block;width:1.1em;color:#5f5e5a}.wk-week td:first-child{padding-left:34px}.wk-table th{white-space:normal;vertical-align:bottom;min-width:70px}.daily-tbl th{white-space:normal;vertical-align:bottom;min-width:70px}.daily-tbl td:nth-child(n+9),.daily-tbl th:nth-child(n+9){background:#eef3fa}.daily-tbl tfoot td:nth-child(n+9){background:#dfe8f4}'+wk_css
    return '<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>РЕСУРС · отчёт</title><style>'+css+'</style></head><body>'+s+'</body></html>'

LOCK_PAGE="""<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Отчёт · вход</title>
<style>body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;background:#f5f4f1;color:#1a1a19;margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center}form{background:#fff;border:1px solid #e5e3db;border-radius:12px;padding:28px;width:min(340px,90vw)}h1{font-size:18px;margin:0 0 6px}p{color:#6b6a65;font-size:13px;margin:0 0 18px}input[type=password]{width:100%;box-sizing:border-box;padding:10px 12px;border:1px solid #d8d6cc;border-radius:8px;font-size:15px}label{display:flex;gap:8px;align-items:center;font-size:13px;color:#5f5e5a;margin:12px 0 16px}button{width:100%;padding:10px;border:0;border-radius:8px;background:#1a1a19;color:#fff;font-size:15px;cursor:pointer}.err{color:#791f1f;min-height:18px;margin:10px 0 0}</style></head>
<body><form id="f"><h1>Отчёт по рекламе</h1><p>Введите пароль, чтобы открыть отчёт</p><input type="password" id="pw" autocomplete="current-password" autofocus><label><input type="checkbox" id="rm"> Запомнить на этом устройстве</label><button>Открыть</button><div class="err" id="e"></div></form>
<script>
const P=__PAYLOAD__,K='rep-key-'+P.s;
const b=x=>Uint8Array.from(atob(x),c=>c.charCodeAt(0));
async function keyFrom(pw){const m=await crypto.subtle.importKey('raw',new TextEncoder().encode(pw),'PBKDF2',false,['deriveKey']);return crypto.subtle.deriveKey({name:'PBKDF2',salt:b(P.s),iterations:P.i,hash:'SHA-256'},m,{name:'AES-GCM',length:256},true,['decrypt'])}
async function open_(k){const h=new TextDecoder().decode(await crypto.subtle.decrypt({name:'AES-GCM',iv:b(P.v)},k,b(P.c)));const d=new DOMParser().parseFromString(h,'text/html');document.replaceChild(document.importNode(d.documentElement,true),document.documentElement)}
(async()=>{try{const r=localStorage.getItem(K);if(r){await open_(await crypto.subtle.importKey('raw',b(r),'AES-GCM',true,['decrypt']));}}catch(_){try{localStorage.removeItem(K)}catch(__){}}})();
document.getElementById('f').addEventListener('submit',async ev=>{ev.preventDefault();const e=document.getElementById('e');e.textContent='';try{const k=await keyFrom(document.getElementById('pw').value);if(document.getElementById('rm').checked){try{const raw=new Uint8Array(await crypto.subtle.exportKey('raw',k));localStorage.setItem(K,btoa(String.fromCharCode(...raw)))}catch(_){}}await open_(k)}catch(_){e.textContent='Неверный пароль'}});
</script></body></html>"""
def protect(page,password):
    # Шифрует готовый отчёт паролем (PBKDF2-SHA256 + AES-256-GCM); расшифровка — в браузере.
    import base64,secrets as sc
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    salt=sc.token_bytes(16);iv=sc.token_bytes(12);it=600000
    key=PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=salt,iterations=it).derive(password.encode())
    ct=AESGCM(key).encrypt(iv,page.encode('utf-8'),None)
    enc=lambda x:base64.b64encode(x).decode()
    return LOCK_PAGE.replace('__PAYLOAD__',json.dumps({'s':enc(salt),'v':enc(iv),'c':enc(ct),'i':it}))

def main():
    with (ROOT/'update.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        cfg=json.loads((ROOT/'config.json').read_text()); result=render(cfg)
        assert len(result)>10000 and 'Креативы' not in result
        if not cfg.get('password'):raise RuntimeError('Не задан пароль отчёта (секрет REPORT_PASSWORD)')
        result=protect(result,cfg['password'])
        temp=ROOT/'report.tmp';temp.write_text(result);os.chmod(temp,0o600);os.replace(temp,ROOT/'report.html')
        (ROOT/'status.json').write_text(json.dumps({'updated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'ok':True}))
        print('RESURS: report updated successfully')
if __name__=='__main__':main()
