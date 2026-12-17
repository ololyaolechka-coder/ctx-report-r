#!/usr/bin/env python3
"""Fetch an atomic, private RESURS (resursstore.com) dashboard snapshot. No credentials in HTML."""
import calendar,csv,datetime as dt,fcntl,html,io,json,os,time,uuid
from pathlib import Path
from decimal import Decimal
import requests

ROOT=Path(__file__).resolve().parent
DIRECT_FILTER=None
def direct_filter(cfg):
    # Контекст = весь рекламный трафик, кроме систем, которые точно не Директ (Google и т. п.).
    # Так в контекст попадает и «Яндекс Директ: Не определено», как бы Метрика его ни обозначала.
    global DIRECT_FILTER
    if DIRECT_FILTER:return DIRECT_FILTER
    others=[];seen=[]
    try:
        q=dict(ids=90348201,date1='2026-11-20',date2=str(dt.date.today()),metrics='ym:s:visits',dimensions='ym:s:automaticAdvEngine',filters="ym:s:automaticTrafficSource=='ad'",accuracy='full',limit=1000)
        r=requests.get('https://api-metrika.yandex.net/stat/v1/data',params=q,headers={'Authorization':'OAuth '+cfg['metrika']},timeout=90)
        if r.status_code!=200:raise RuntimeError('HTTP '+str(r.status_code))
        for x in r.json().get('data',[]):
            d=x['dimensions'][0];i=d.get('id');nm=str(d.get('name') or '');low=nm.lower()
            seen.append(f"{i}={nm} ({x['metrics'][0]:.0f})")
            if i and 'директ' not in low and 'direct' not in low and not ('яндекс' in low and 'не определ' in low):others.append(str(i))
    except Exception as ex:
        print('WARNING AdvEngine list:',ex,'— считаю контекстом только ya_direct')
        DIRECT_FILTER="ym:s:automaticAdvEngine=='ya_direct'";return DIRECT_FILTER
    print('Ad engines in Metrika:',seen,'| excluded:',others)
    DIRECT_FILTER="ym:s:automaticTrafficSource=='ad'"+(" AND ym:s:automaticAdvEngine!.("+','.join("'"+i.replace("'","")+"'" for i in others)+")" if others else '')
    print('Context filter:',DIRECT_FILTER)
    return DIRECT_FILTER

def metrika(cfg,a,b,dimensions=None,site=False,filters=None):
    q=dict(ids=90348201,date1=str(a),date2=str(b),metrics='ym:s:visits,ym:s:ecommerceRevenue,ym:s:goal297400586users,ym:s:goal3090348201reaches',accuracy='full',currency='RUB',limit=100000)
    if site:q['metrics']+=',ym:s:bounceRate,ym:s:pageDepth,ym:s:avgVisitDurationSeconds'
    if not site:q['filters']=direct_filter(cfg)
    if filters:q['filters']=filters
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
    cost,imp,clk,rev,carts,buys=v[0],v[1],v[2],v[4],v[5],v[6]
    return [n(imp),n(clk),pct(clk,imp),rub2(cost,clk),n(cost,True),n(carts),pct(carts,clk),rub0(cost,carts),n(buys),pct(buys,carts),rub0(cost,buys),n(rev,True),pct(cost,rev) if rev else '—']
def weekly(cfg,daily,start,end,total):
    # Месяц → недели пн–вс, обрезанные по границам месяца и периода отчёта (как в сводной Excel).
    months={};d=start
    while d<=end:
        last=dt.date(d.year,d.month,calendar.monthrange(d.year,d.month)[1])
        b=min(d+dt.timedelta(days=6-d.weekday()),last,end)
        months.setdefault((d.year,d.month),[]).append((d,b));d=b+dt.timedelta(days=1)
    stats=lambda a,b:totals(daily,a,b)+metrika(cfg,a,b)['totals']
    head=['Период','Показы','Клики','CTR','CPC','Расход с НДС','Перешли в корзину · люди','CR в корзину','Стоимость перехода в корзину','Покупки','CR покупки из корзины','CPA','Доход','ДРР']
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

# ───────── Дополнительные блоки: бюджет, кампании, блогеры, сверка заказов ─────────
MONTHS_GEN={'январь':1,'февраль':2,'март':3,'апрель':4,'май':5,'июнь':6,'июль':7,'август':8,'сентябрь':9,'октябрь':10,'ноябрь':11,'декабрь':12}
GOAL_CART,GOAL_BUY='297400586','3090348201'

def num(x):
    s=str(x or '').replace('\xa0','').replace(' ','').replace(' ','').replace('₽','').replace('×','').strip()
    s=s.replace(',','.')
    try:return float(s)
    except ValueError:return 0.0

def sheet_rows(sheet_id,gid=None,name=None):
    # Открытая по ссылке Google-таблица → строки CSV (без кэша, каждый запуск свежие данные).
    q={'tqx':'out:csv'}
    if gid is not None:q['gid']=str(gid)
    if name:q['sheet']=name
    r=requests.get(f'https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq',params=q,timeout=60)
    if r.status_code!=200:raise RuntimeError(f'Google Sheets HTTP {r.status_code}')
    return list(csv.reader(io.StringIO(r.content.decode('utf-8'))))

def mediaplan(cfg):
    # План по месяцам из вкладки «×2 · С комиссией»: контекст, промостраницы, инфлюенс.
    rows=sheet_rows(cfg['mediaplan_sheet'],name=cfg.get('mediaplan_tab','×2 · С комиссией'))
    head=rows[0];cols={}
    for i,h in enumerate(head):
        p=h.strip().lower().split()
        if len(p)==2 and p[0] in MONTHS_GEN and p[1].isdigit():cols[i]=(int(p[1]),MONTHS_GEN[p[0]])
    if not cols:raise RuntimeError('в медиаплане не найдены колонки месяцев')
    plan={}
    for r in rows[1:]:
        label=(r[0] if r else '').strip().lower()
        for key,prefix in [('context','контекст'),('promo','промостраницы'),('influence','инфлюенс')]:
            if label.startswith(prefix) and key not in plan:
                plan[key]={ym:num(r[i]) for i,ym in cols.items() if i<len(r) and str(r[i]).strip()}
    return plan,sorted(cols.values())

def parse_day(s,start):
    s=str(s).strip()
    import re
    m=re.search(r'(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?',s)
    if not m:return None
    d,mo,y=int(m.group(1)),int(m.group(2)),m.group(3)
    if y:y=int(y);y=y+2000 if y<100 else y
    else:y=start.year if mo>=start.month else start.year+1
    try:return dt.date(y,mo,d)
    except ValueError:return None

MONTHS_NOM=['Январь','Февраль','Март','Апрель','Май','Июнь','Июль','Август','Сентябрь','Октябрь','Ноябрь','Декабрь']
def multi_num(x):
    # «1086-сторис / 3370- рилс» → 4456; «5129» → 5129
    import re
    parts=re.findall(r'\d[\d\u00a0 ]*',str(x or ''))
    return sum(num(p) for p in parts)

def bloggers(cfg,start,end):
    # Вкладки по месяцам: «Ноябрь 26», «Декабрь 26», … Только нужные колонки; адреса, контакты и трек-номера не читаются.
    tabs=[];seen=set();y,m=start.year,start.month
    last=(end.year,end.month+1) if end.month<12 else (end.year+1,1)
    while (y,m)<=last:
        name=f'{MONTHS_NOM[m-1]} {str(y)[2:]}'
        try:rows=sheet_rows(cfg['bloggers_sheet'],name=name)
        except Exception:rows=None
        key=json.dumps(rows,ensure_ascii=False) if rows else ''
        if rows and key not in seen:seen.add(key);tabs.append(((y,m),rows))
        y,m=(y,m+1) if m<12 else (y+1,1)
    if not tabs:tabs=[((start.year,start.month),sheet_rows(cfg['bloggers_sheet'],gid=cfg.get('bloggers_gid',0)))]
    out=[]
    for (ty,tm),rows in tabs:
        head=[h.strip().lower() for h in rows[0]]
        def col(*keys):
            for k in keys:
                for i,h in enumerate(head):
                    if h.startswith(k):return i
            return None
        c=dict(date=col('слот для публикации','дата'),name=col('блогер'),platform=col('платформа'),fmt=col('формат'),forecast=col('прогноз просмотров'),cost=col('стоимость'),status=col('статус публикации'),views=col('просмотры'),likes=col('лайки'),comment=col('комментарий'))
        if c['name'] is None:continue
        for r in rows[1:]:
            g=lambda k:(r[c[k]].strip() if c[k] is not None and c[k]<len(r) else '')
            name=g('name').split('\n')[0].strip()
            if not name or not g('status'):continue  # без статуса — кандидаты, в отчёт не идут
            d=parse_day(g('date'),dt.date(ty,tm,1))
            out.append(dict(month=(ty,tm),date=d,date_raw=g('date') or MONTHS_NOM[tm-1].lower(),name=name,platform=g('platform'),fmt=g('fmt').split('\n')[0],forecast=num(g('forecast')),cost=num(g('cost')),status=g('status'),views=multi_num(g('views')),likes=multi_num(g('likes')),barter=barter_sum(g('comment')),is_barter='бартер' in g('comment').lower()))
    return out

def barter_sum(text):
    # «бартер 14к», «бартер 14 000», «серт на 12к» → сумма бартера в рублях
    import re
    t=str(text).lower().replace('\xa0',' ')
    m=re.search(r'(?:бартер|серт\w*)\D{0,12}?(\d[\d ]*(?:[.,]\d+)?)\s*(к|тыс)?',t)
    if not m:return 0.0
    g=m.group(1).strip()
    if re.fullmatch(r'\d{1,3}([.,]\d{3})+',g):g=re.sub(r'[.,]','',g)
    v=num(g);return v*1000 if m.group(2) else v

def bloggers_plan(cfg):
    # Вкладка «Блогеры» медиаплана: бартер — вся колонка «Бартер, ₽»; платные — «Калькулятор платных размещений».
    rows=sheet_rows(cfg['mediaplan_sheet'],gid=cfg.get('bloggers_plan_gid',732026054))
    head=[h.strip().lower() for h in rows[0]]
    bc=next(i for i,h in enumerate(head) if h.startswith('бартер'))
    calc=next(i for i,r in enumerate(rows) if len(r)>1 and r[1].strip().lower().startswith('калькулятор'))
    barter=[num(r[bc]) for r in rows[1:calc] if len(r)>bc and num(r[bc])>0]
    paid_total=num(rows[calc][bc]) if len(rows[calc])>bc else 0
    paid=[]
    for r in rows[calc+1:]:
        if len(r)>bc and r[1].strip() and r[1].strip().lower()!='блогер' and r[2].strip() and r[2].strip().lower()!='не брать' and num(r[bc])>0:paid.append(num(r[bc]))
    return dict(barter_sum=sum(barter),barter_cnt=len(barter),paid_sum=paid_total or sum(paid),paid_cnt=len(paid))

def direct_campaigns(cfg,a,b):
    # Только расход, показы и клики — результат по кампаниям берём из Метрики (как и итог отчёта).
    body={'params':{'SelectionCriteria':{'DateFrom':str(a),'DateTo':str(b)},
        'FieldNames':['CampaignId','CampaignName','Impressions','Clicks','Cost'],'ReportName':'Resurs_c_'+uuid.uuid4().hex,
        'ReportType':'CAMPAIGN_PERFORMANCE_REPORT','DateRangeType':'CUSTOM_DATE','Format':'TSV','IncludeVAT':'YES'}}
    headers={'Authorization':'Bearer '+cfg['direct'],'Accept-Language':'ru','processingMode':'auto','returnMoneyInMicros':'false','skipReportHeader':'true','skipReportSummary':'true'}
    if cfg.get('client_login'):headers['Client-Login']=cfg['client_login']
    f=lambda v:0.0 if v in ('--','',None) else float(Decimal(v))
    for _ in range(90):
        r=requests.post('https://api.direct.yandex.com/json/v5/reports',json=body,headers=headers,timeout=90)
        if r.status_code==200:
            return [dict(id=str(row['CampaignId']),name=row['CampaignName'],cost=f(row['Cost']),imp=f(row['Impressions']),clk=f(row['Clicks'])) for row in csv.DictReader(io.StringIO(r.text),delimiter='\t')]
        if r.status_code not in (201,202):raise RuntimeError('Direct campaigns HTTP '+str(r.status_code)+': '+r.text[:800])
        time.sleep(min(30,max(1,int(r.headers.get('retryIn',5)))))
    raise RuntimeError('Direct campaign report timed out')

def campaigns_data(cfg,a,b):
    rows={r['id']:dict(r,vis=0.0,rev=0.0,cart=0.0,buy=0.0) for r in direct_campaigns(cfg,a,b)}
    by_name={r['name']:k for k,r in rows.items()}
    met=metrika(cfg,a,b,'ym:s:automaticDirectClickOrder')
    other=dict(id='',name='Кампания не определена Метрикой',cost=0.0,imp=0.0,clk=0.0,vis=0.0,rev=0.0,cart=0.0,buy=0.0)
    for x in met['data']:
        d=x['dimensions'][0];cid=str(d.get('id') or '');nm=d.get('name') or ''
        key=cid if cid in rows else by_name.get(nm)
        tgt=rows[key] if key else other
        for k,i in [('vis',0),('rev',1),('cart',2),('buy',3)]:tgt[k]+=x['metrics'][i]
    out=list(rows.values())
    if other['vis'] or other['rev'] or other['buy']:out.append(other)
    tot=met['totals']
    return out,dict(cost=sum(r['cost'] for r in out),imp=sum(r['imp'] for r in out),clk=sum(r['clk'] for r in out),vis=tot[0],rev=tot[1],cart=tot[2],buy=tot[3])

CAMPAIGN_TYPES=[('epk','ЕПК · товарная по фиду'),('retarget','Ретаргетинг'),('search','Поиск'),('lal','РСЯ · аудитории'),('interest','РСЯ · аудитории'),('rsya','РСЯ')]
def campaign_type(name):
    low=name.lower()
    for key,label in CAMPAIGN_TYPES:
        if key in low:return label
    return 'Другое'

def campaign_table(data):
    rows,tot=data
    order={label:i for i,(_,label) in enumerate(CAMPAIGN_TYPES)}
    kind=lambda r:'—' if not r['id'] else campaign_type(r['name'])
    rows=sorted(rows,key=lambda r:(not r['id'],order.get(kind(r),99),-r['cost']))
    def cells(label,k,r):
        return [label,k,n(r['cost'],True),n(r['imp']),n(r['clk']),pct(r['clk'],r['imp']),rub2(r['cost'],r['clk']),n(r['vis']),n(r['cart']),n(r['buy']),n(r['rev'],True),rub0(r['cost'],r['buy']),pct(r['cost'],r['rev']) if r['rev'] and r['cost'] else '—']
    return table(['Кампания','Тип','Расход с НДС','Показы','Клики','CTR','CPC','Визиты','Корзина · люди','Покупки','Доход','CPO','ДРР'],[cells(r['name'],kind(r),r) for r in rows],cells('Итого','',tot))

def safe(block_title,fn):
    # Сбой дополнительного блока не должен ломать весь отчёт.
    try:return fn()
    except Exception as ex:
        print(f'WARNING {block_title}: {ex}')
        return '<h2>'+e(block_title)+'</h2><p class="sub warn">Блок временно недоступен: '+e(str(ex)[:200])+'</p>'

def budget_block(cfg,daily,start,end):
    if not cfg.get('mediaplan_sheet'):return '<h2>Бюджет · план и остаток</h2><p class="sub warn">Медиаплан не подключён (секрет MEDIAPLAN_SHEET_ID).</p>'
    plan,months=mediaplan(cfg)
    ctx=plan.get('context',{});promo=plan.get('promo',{});infl=plan.get('influence',{})
    y,m=end.year,end.month;dim=calendar.monthrange(y,m)[1];ms=dt.date(y,m,1)
    fact=totals(daily,max(ms,start),end)[0]
    p=ctx.get((y,m),0);left=p-fact;days_left=dim-end.day
    s='<h2>Бюджет · '+MONTHS[m-1].lower()+' '+str(y)+'</h2><p class="sub">План — медиаплан (вкладка «×2 · С комиссией», с НДС и сбором 3%, без комиссии агентства) · факт Директа — с НДС · по '+end.strftime('%d.%m.%Y')+' · до конца месяца '+str(days_left)+' дн.</p><div class="kpi-grid">'
    forecast=fact/end.day*dim if end.day else 0
    for label,val,sub in [('План · контекст',n(p,True),''),('Факт · контекст',n(fact,True),'потрачено '+(f'{fact/p*100:.0f}%' if p else '—')),
                          ('Остаток · контекст',n(left,True),(rub0(left,days_left)+' в день до конца месяца') if days_left>0 and left>0 else ('перерасход' if left<0 else '')),
                          ('Прогноз на конец месяца',n(forecast,True),'при текущем темпе · '+(f'{forecast/p*100:.0f}% плана' if p else '—'))]:
        s+='<div class="kpi"><div class="kpi-label">'+label+'</div><div class="kpi-value">'+val+'</div><div class="kpi-delta">'+e(sub)+'</div></div>'
    s+='</div>'
    rows=[];tp=tf=tpr=0
    for (yy,mm) in months:
        a=dt.date(yy,mm,1);b=dt.date(yy,mm,calendar.monthrange(yy,mm)[1])
        if a>end:continue  # новый месяц появляется, когда наступит
        f=totals(daily,max(a,start),min(b,end))[0]
        pc=ctx.get((yy,mm),0);pr=promo.get((yy,mm),0);tp+=pc;tf+=f;tpr+=pr
        state='идёт' if (yy,mm)==(y,m) else 'завершён'
        rows.append([MONTHS[mm-1]+' '+str(yy),state,n(pc,True),n(f,True),n(pc-f,True),(f'{f/pc*100:.0f}%' if pc else '—'),n(pr,True),'—'])
    s+='<h3 class="h3">Помесячно</h3>'+table(['Месяц','Статус','Контекст · план','Контекст · факт','Контекст · остаток','Потрачено','Промостраницы · план','Промостраницы · факт'],rows,
        ['Итого','',n(tp,True),n(tf,True),n(tp-tf,True),f'{tf/tp*100:.0f}%' if tp else '—',n(tpr,True),'—'])
    s+='<p class="sub">Промостраницы ещё не запущены — факт появится после запуска (по UTM). Блогеры — отдельным блоком ниже.</p>'
    return s

def campaigns_block(cfg,start,end):
    wa=end-dt.timedelta(days=6)
    s='<h2>Кампании</h2><p class="sub">Расход, показы, клики — Директ (с НДС) · визиты, корзины, покупки и доход — Метрика по автоматической атрибуции, как в итогах отчёта · в итоге «Корзина · люди» — уникальные люди за период, поэтому может быть меньше суммы строк</p>'
    s+='<h3 class="h3">Накопительно · '+period(start,end)+'</h3>'+campaign_table(campaigns_data(cfg,start,end))
    s+='<h3 class="h3">За 7 дней · '+period(wa,end)+'</h3>'+campaign_table(campaigns_data(cfg,wa,end))
    return s

def bloggers_block(cfg,blog,start,end):
    s='<h2>Блогеры</h2><p class="sub">План — вкладка «Блогеры» медиаплана, на весь период · факт — таблица выходов, только опубликованные</p>'
    try:
        pl=bloggers_plan(cfg)
        pub=[b for b in blog if 'опубликов' in b['status'].lower()]
        fb=[b for b in pub if b['is_barter']];fp=[b for b in pub if not b['is_barter']]
        fb_sum=sum(b['barter'] for b in fb);fp_sum=sum(b['cost'] for b in pub)
        waiting=[b for b in blog if 'опубликов' not in b['status'].lower()]
        prc=lambda f,p:f'{f/p*100:.0f}%' if p else '—'
        s+='<div class="kpi-grid">'
        for label,val,sub in [('Бартер · потрачено',n(fb_sum,True),'из '+n(pl['barter_sum'],True)+' · '+prc(fb_sum,pl['barter_sum'])),('Бартерных размещений',n(len(fb)),'из '+n(pl['barter_cnt'])+' в плане'),
                              ('Платные · потрачено',n(fp_sum,True),'из '+n(pl['paid_sum'],True)+' · '+prc(fp_sum,pl['paid_sum'])),('Платных размещений',n(len(fp)),'из '+n(pl['paid_cnt'])+' в плане')]:
            s+='<div class="kpi"><div class="kpi-label">'+label+'</div><div class="kpi-value">'+val+'</div><div class="kpi-delta">'+e(sub)+'</div></div>'
        s+='</div>'
        s+=table(['','Бартер','Платные','Итого'],[
            ['План · сумма',n(pl['barter_sum'],True),n(pl['paid_sum'],True),n(pl['barter_sum']+pl['paid_sum'],True)],
            ['Факт · сумма',n(fb_sum,True),n(fp_sum,True),n(fb_sum+fp_sum,True)],
            ['Остаток',n(pl['barter_sum']-fb_sum,True),n(pl['paid_sum']-fp_sum,True),n(pl['barter_sum']+pl['paid_sum']-fb_sum-fp_sum,True)],
            ['План · размещений',n(pl['barter_cnt']),n(pl['paid_cnt']),n(pl['barter_cnt']+pl['paid_cnt'])],
            ['Факт · опубликовано',n(len(fb)),n(len(fp)),n(len(pub))]])
        s+='<p class="sub">Бартерным считается размещение, у которого в комментарии есть слово «бартер»; сумма бартера берётся из комментария (например, «бартер 14к»), а стоимость в таблице — платная часть. В плане бартера — вся колонка «Бартер, ₽», в плане платных — «Калькулятор платных размещений». Ещё не вышло по таблице выходов: '+n(len(waiting))+'.</p>'
    except Exception as ex:
        print('WARNING bloggers plan:',ex);s+='<p class="sub warn">План по блогерам временно недоступен: '+e(str(ex)[:200])+'</p>'
    months=sorted({b['month'] for b in blog})
    if months:
        mrows=[];T=[0]*7
        for ym in months:
            mb=[b for b in blog if b['month']==ym];pub=[b for b in mb if 'опубликов' in b['status'].lower()]
            v=[len([b for b in pub if b['is_barter']]),len([b for b in pub if not b['is_barter']]),sum(b['barter'] for b in pub if b['is_barter']),sum(b['cost'] for b in pub),sum(b['views'] for b in pub),len(mb)-len(pub)]
            T=[a+b for a,b in zip(T,v+[0])]
            mrows.append([MONTHS_NOM[ym[1]-1]+' '+str(ym[0]),n(v[0]),n(v[1]),n(v[2],True),n(v[3],True),n(v[4]),rub0((v[2]+v[3])*1000,v[4]) if v[4] else '—',n(v[5])])
        s+='<h3 class="h3">По месяцам</h3>'+table(['Месяц','Опубликовано · бартер','Опубликовано · платные','Бартер · сумма','Платные · сумма','Просмотры','CPM (бартер + оплата)','В работе'],mrows,
            ['Итого',n(T[0]),n(T[1]),n(T[2],True),n(T[3],True),n(T[4]),rub0((T[2]+T[3])*1000,T[4]) if T[4] else '—',n(T[5])])
        s+='<p class="sub">«В работе» — размещения со статусом, но ещё не опубликованные (переговоры, документы, ожидание выхода). Строки без статуса считаются кандидатами и в отчёт не попадают.</p>'
    s+='<h3 class="h3">Размещения</h3><p class="sub">Переходы на сайт из соцсетей (автоматическая атрибуция) в день выхода и 2 дня после — против среднего за 7 дней до выхода</p>'
    if not blog:return s+'<p class="sub">В таблице пока нет размещений.</p>'
    soc_a=min([b['date'] for b in blog if b['date']]+[start])-dt.timedelta(days=7)
    soc=metrika(cfg,soc_a,end,'ym:s:date',True,filters="ym:s:automaticTrafficSource=='social'")
    soc_by={r['dimensions'][0]['name']:r['metrics'][0] for r in soc['data']}
    site=metrika(cfg,soc_a,end,'ym:s:date',True)
    site_by={r['dimensions'][0]['name']:r['metrics'] for r in site['data']}
    rng=lambda a,b:[a+dt.timedelta(days=i) for i in range((b-a).days+1)]
    rows=[];tc=tb=tv=0
    for b in sorted(blog,key=lambda x:(x['month'],x['date'] or dt.date(2100,1,1))):
        d=b['date'];pub='опубликов' in b['status'].lower()
        spend=b['cost']+(b['barter'] if b['is_barter'] else 0)
        cpv=rub2(spend,b['views']) if pub and b['views'] and spend else '—'
        cpm=rub0(spend*1000,b['views']) if pub and b['views'] and spend else '—'
        if d and d<=end:
            win=rng(d,min(d+dt.timedelta(days=2),end));before=rng(d-dt.timedelta(days=7),d-dt.timedelta(days=1))
            sv=sum(soc_by.get(str(x),0) for x in win);base=sum(soc_by.get(str(x),0) for x in before)/7*len(win)
            vis=sum(site_by.get(str(x),[0]*7)[0] for x in win);buys=sum(site_by.get(str(x),[0]*7)[3] for x in win)
            lift=(f'{(sv/base-1)*100:+.0f}%' if base else '—')
            cells=[n(sv),n(base),lift,n(vis),n(buys)]
        else:cells=['—']*5
        if pub:tc+=b['cost'];tb+=(b['barter'] if b['is_barter'] else 0);tv+=b['views']
        rows.append([d.strftime('%d.%m.%Y') if d else (b['date_raw'] or '—'),b['name'],b['platform'],b['fmt'],'Бартер'+(' + оплата' if b['cost'] else '') if b['is_barter'] else 'Платно',b['status'] or '—',n(b['cost'],True) if b['cost'] else '—',n(b['barter'],True) if b['is_barter'] and b['barter'] else ('есть' if b['is_barter'] else '—'),n(b['forecast']) if b['forecast'] else '—',n(b['views']) if b['views'] else '—',cpv,cpm]+cells)
    s+=table(['Дата','Блогер','Площадка','Формат','Тип','Статус','Стоимость','Бартер','Прогноз просмотров','Просмотры','CPV (оплата + бартер)','CPM (оплата + бартер)','Соцсети · визиты (3 дня)','Соцсети · обычный уровень','Прирост','Весь сайт · визиты (3 дня)','Весь сайт · покупки (3 дня)'],rows,
        ['Итого · опубликовано','','','','','',n(tc,True),n(tb,True),'',n(tv),rub2(tc+tb,tv),rub0((tc+tb)*1000,tv),'','','','',''])
    s+='<p class="sub">«Обычный уровень» — среднее число визитов из соцсетей в день за неделю до выхода × число дней окна. Прирост показывает связь по времени, а не доказанный эффект: в те же дни могли работать и другие источники.</p>'
    return s

def purchases_ids(cfg,a,b):
    # Номера заказов из электронной коммерции Метрики (если сайт их передаёт) — для сверки в браузере.
    q=dict(ids=90348201,date1=str(a),date2=str(b),metrics='ym:s:ecommercePurchases,ym:s:ecommerceRevenue',dimensions='ym:s:purchaseID,ym:s:date',accuracy='full',currency='RUB',limit=100000)
    r=requests.get('https://api-metrika.yandex.net/stat/v1/data',params=q,headers={'Authorization':'OAuth '+cfg['metrika']},timeout=90)
    if r.status_code!=200:raise RuntimeError('Metrika purchaseID HTTP '+str(r.status_code))
    return [[x['dimensions'][0]['name'],x['dimensions'][1]['name'],x['metrics'][1]] for x in r.json().get('data',[]) if x['dimensions'][0]['name']]

def reconcile_block(cfg,start,end,site_by):
    daily={d:[site_by.get(d,[0]*7)[3],site_by.get(d,[0]*7)[1]] for d in sorted(site_by)}
    try:ids=purchases_ids(cfg,start,end);ids_note=''
    except Exception as ex:ids=[];ids_note=str(ex)[:120]
    data=json.dumps({'start':str(start),'end':str(end),'daily':daily,'ids':ids,'ids_note':ids_note},ensure_ascii=False).replace('</','<\\/')
    return ('<h2>Сверка: покупки Метрики и заказы сайта</h2><p class="sub">Загрузите выгрузку заказов из Tilda (CSV). Файл обрабатывается только в вашем браузере: никуда не отправляется и не сохраняется на сервере. '
        'В памяти браузера остаются только номер, дата, сумма и статус заказа — без имён и контактов.</p>'
        '<div class="rec"><input type="file" id="rec-file" accept=".csv,.txt,text/csv"> <button type="button" id="rec-clear">Очистить</button><div id="rec-map"></div><div id="rec-out"></div></div>'
        '<script id="rec-data" type="application/json">'+data+'</script><script>'+RECONCILE_JS+'</script>')

RECONCILE_JS=r"""
(function(){
const D=JSON.parse(document.getElementById('rec-data').textContent),KEY='rec-orders-v1';
const $=id=>document.getElementById(id),esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmt=v=>Math.round(v).toLocaleString('ru-RU').replace(/,/g,' '),rub=v=>fmt(v)+' ₽';
function parseCSV(t){t=t.replace(/^﻿/,'');const first=t.split(/\r?\n/)[0]||'';const cnt=c=>first.split(c).length;const sep=[';',',','\t'].sort((a,b)=>cnt(b)-cnt(a))[0];
 const rows=[];let row=[],f='',q=false;for(let i=0;i<t.length;i++){const c=t[i];if(q){if(c=='"'){if(t[i+1]=='"'){f+='"';i++}else q=false}else f+=c}else if(c=='"')q=true;else if(c==sep){row.push(f);f=''}else if(c=='\n'||c=='\r'){if(c=='\r'&&t[i+1]=='\n')i++;row.push(f);rows.push(row);row=[];f=''}else f+=c}
 if(f||row.length){row.push(f);rows.push(row)}return rows.filter(r=>r.some(x=>x.trim()))}
const BAD=['телефон','phone','почт','email','e-mail','имя','name','фио','адрес','address','комментар'];
const guess=(head,keys)=>{for(const k of keys){const i=head.findIndex(h=>{const l=h.toLowerCase();return l.includes(k)&&!BAD.some(b=>l.includes(b))});if(i>=0)return i}return -1};
function toDate(s){s=String(s).trim();let m=s.match(/(\d{4})-(\d{2})-(\d{2})/);if(m)return m[1]+'-'+m[2]+'-'+m[3];m=s.match(/(\d{1,2})\.(\d{1,2})\.(\d{2,4})/);if(m){let y=m[3].length==2?'20'+m[3]:m[3];return y+'-'+m[2].padStart(2,'0')+'-'+m[1].padStart(2,'0')}return ''}
const toNum=s=>{s=String(s).replace(/[^\d,.\-]/g,'');if(s.includes(',')&&!s.includes('.'))s=s.replace(',','.');else s=s.replace(/,/g,'');const v=parseFloat(s);return isNaN(v)?0:v};
function save(o){try{localStorage.setItem(KEY,JSON.stringify(o))}catch(_){}}
function load(){try{return JSON.parse(localStorage.getItem(KEY)||'null')}catch(_){return null}}
function onFile(text){const rows=parseCSV(text);if(rows.length<2){$('rec-out').innerHTML='<p class="warn">Файл пустой или не CSV.</p>';return}
 const head=rows[0].map(h=>h.trim());const sel={id:guess(head,['номер заказа','order id','orderid','id заказа','tranid','payment id','номер']),date:guess(head,['дата','date','created','время']),sum:guess(head,['сумма','amount','итого','total','price','стоимость']),status:guess(head,['статус оплаты','статус','status','payment'])};
 const opt=(k,label)=>'<label>'+label+' <select data-k="'+k+'"><option value="-1">—</option>'+head.map((h,i)=>'<option value="'+i+'"'+(sel[k]==i?' selected':'')+'>'+esc(h)+'</option>').join('')+'</select></label>';
 $('rec-map').innerHTML='<p class="sub">Проверьте колонки файла:</p>'+opt('id','Номер заказа')+opt('date','Дата')+opt('sum','Сумма')+opt('status','Статус');
 const apply=()=>{$('rec-map').querySelectorAll('select').forEach(s=>sel[s.dataset.k]=+s.value);
  // Оставляем только номер, дату, сумму и статус — персональные данные дальше не идут.
  const orders=rows.slice(1).map(r=>({id:sel.id>=0?String(r[sel.id]||'').trim():'',date:sel.date>=0?toDate(r[sel.date]):'',sum:sel.sum>=0?toNum(r[sel.sum]):0,status:sel.status>=0?String(r[sel.status]||'').trim():''})).filter(o=>o.date);
  const o={orders,statuses:null};save(o);render(o)};
 $('rec-map').querySelectorAll('select').forEach(s=>s.onchange=apply);apply()}
function render(o){if(!o){$('rec-out').innerHTML='';return}
 const all=[...new Set(o.orders.map(x=>x.status))];const on=o.statuses||all;
 let h='';if(all.length>1||all[0])h+='<p class="sub">Учитывать статусы: '+all.map(s=>'<label class="chk"><input type="checkbox" data-s="'+esc(s)+'"'+(on.includes(s)?' checked':'')+'> '+esc(s||'(пусто)')+'</label>').join(' ')+'</p>';
 const inP=o.orders.filter(x=>x.date>=D.start&&x.date<=D.end&&on.includes(x.status)),out=o.orders.length-o.orders.filter(x=>x.date>=D.start&&x.date<=D.end).length;
 const by={};inP.forEach(x=>{(by[x.date]=by[x.date]||[0,0]);by[x.date][0]++;by[x.date][1]+=x.sum});
 const days=Object.keys(D.daily).filter(d=>d>=D.start&&d<=D.end).sort();let T=[0,0,0,0],TM=0;
 h+='<div class="table-wrap"><table><thead><tr><th>Дата</th><th>Заказы · сайт (файл)</th><th>Сумма · сайт</th><th>Покупки · Метрика</th><th>Доход · Метрика</th><th>Разница заказов</th><th>Доля заказов, видимых в Метрике</th></tr></thead><tbody>';
 for(const d of days){const f=by[d]||[0,0],m=D.daily[d];T[0]+=f[0];T[1]+=f[1];T[2]+=m[0];T[3]+=m[1];TM+=Math.min(m[0],f[0]);
  h+='<tr><td>'+d.slice(8)+'.'+d.slice(5,7)+'</td><td>'+fmt(f[0])+'</td><td>'+rub(f[1])+'</td><td>'+fmt(m[0])+'</td><td>'+rub(m[1])+'</td><td>'+(m[0]-f[0]>0?'+':'')+fmt(m[0]-f[0])+'</td><td>'+(f[0]?Math.round(Math.min(m[0],f[0])/f[0]*100)+'%':'—')+'</td></tr>'}
 h+='</tbody><tfoot><tr><td>Итого</td><td>'+fmt(T[0])+'</td><td>'+rub(T[1])+'</td><td>'+fmt(T[2])+'</td><td>'+rub(T[3])+'</td><td>'+(T[2]-T[0]>0?'+':'')+fmt(T[2]-T[0])+'</td><td>'+(T[0]?Math.round(TM/T[0]*100)+'%':'—')+'</td></tr></tfoot></table></div>';
 if(out)h+='<p class="sub">Вне периода отчёта ('+D.start.split('-').reverse().join('.')+'–'+D.end.split('-').reverse().join('.')+'), строк: '+out+' — не учитываются.</p>';
 if(D.ids.length){const mids=new Set(D.ids.map(x=>String(x[0]).trim())),fids=new Set(inP.map(x=>x.id));
  const miss=inP.filter(x=>x.id&&!mids.has(x.id)),extra=D.ids.filter(x=>!fids.has(String(x[0]).trim()));const match=inP.filter(x=>mids.has(x.id)).length;
  h+='<h3 class="h3">По номерам заказов</h3><p class="sub">Совпало: '+match+' · есть на сайте, нет в Метрике: '+miss.length+' · есть в Метрике, нет в файле: '+extra.length+'</p>';
  if(!match&&inP.length)h+='<p class="sub warn">Ни один номер не совпал — вероятно, Tilda передаёт в Метрику другой идентификатор заказа. Сверка по дням выше остаётся корректной.</p>';
  else if(miss.length)h+='<div class="table-wrap"><table><thead><tr><th>Нет в Метрике · номер</th><th>Дата</th><th>Сумма</th><th>Статус</th></tr></thead><tbody>'+miss.slice(0,50).map(x=>'<tr><td>'+esc(x.id)+'</td><td>'+x.date.split('-').reverse().join('.')+'</td><td>'+rub(x.sum)+'</td><td>'+esc(x.status)+'</td></tr>').join('')+'</tbody></table></div>'}
 else h+='<p class="sub">Номера заказов из Метрики недоступны'+(D.ids_note?' ('+esc(D.ids_note)+')':'')+' — сверка только по дням.</p>';
 $('rec-out').innerHTML=h;
 $('rec-out').querySelectorAll('input[data-s]').forEach(c=>c.onchange=()=>{o.statuses=[...$('rec-out').querySelectorAll('input[data-s]:checked')].map(x=>x.dataset.s);save(o);render(o)})}
$('rec-file').onchange=ev=>{const f=ev.target.files[0];if(!f)return;const r=new FileReader();r.onload=()=>{let t=r.result;if(t.includes('�')){const r2=new FileReader();r2.onload=()=>onFile(r2.result);r2.readAsText(f,'windows-1251')}else onFile(t)};r.readAsText(f,'utf-8')};
$('rec-clear').onclick=()=>{try{localStorage.removeItem(KEY)}catch(_){}$('rec-map').innerHTML='';$('rec-out').innerHTML='';$('rec-file').value=''};
render(load());
})();
"""

def render(cfg):
    today=dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date(); end=today-dt.timedelta(days=1)
    start=dt.date(2026,11,20)  # запуск рекламы РЕСУРС
    daily=direct(cfg,min(start,end-dt.timedelta(days=13)),end)
    met=metrika(cfg,start,end,'ym:s:date')
    by_date={r['dimensions'][0]['name']:r['metrics'] for r in met['data']}
    wa=end-dt.timedelta(days=6); pa=wa-dt.timedelta(days=7); pe=wa-dt.timedelta(days=1)
    last=totals(daily,wa,end)+metrika(cfg,wa,end)['totals']; old=totals(daily,pa,pe)+metrika(cfg,pa,pe)['totals']
    metrics=[('Расход с НДС',True),('Показы',False),('Клики',False),('Визиты',False),('Доход',True),('Перешли в корзину · люди',False),('Покупки',False)]
    s='<h1>РЕСУРС · resursstore.com</h1><p class="sub">Обновлено '+dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime('%d.%m.%Y в %H:%M')+' (МСК) · данные по '+end.strftime('%d.%m.%Y')+'</p><h2>Итого · контекст за 7 дней</h2><p class="sub">'+period(wa,end)+' · сравнение с '+period(pa,pe)+'</p><div class="kpi-grid">'
    for (label,money),a,b in zip(metrics,old,last):s+='<div class="kpi"><div class="kpi-label">'+label+'</div><div class="kpi-value">'+n(b,money)+'</div><div class="kpi-delta">'+delta(a,b)+'</div></div>'
    cpl_new=last[0]/last[6] if last[6] else 0; cpl_old=old[0]/old[6] if old[6] else 0
    s+='<div class="kpi"><div class="kpi-label">CPL · расход на покупку</div><div class="kpi-value">'+(n(cpl_new,True) if last[6] else '—')+'</div><div class="kpi-delta">'+(delta(cpl_old,cpl_new) if last[6] else 'нет покупок')+'</div></div>'
    s+='</div>'
    if last[5]==0:s+='<p class="sub">Корзины: цель «Корзина» не зарегистрировала посетителей за эти 7 дней. Требуется проверить настройку цели.</p>'
    blog=[];blog_err=''
    if cfg.get('bloggers_sheet'):
        try:blog=bloggers(cfg,start,end)
        except Exception as ex:blog_err=str(ex)[:200];print('WARNING bloggers:',ex)
    s+=safe('Бюджет · план и остаток',lambda:budget_block(cfg,daily,start,end))
    s+=safe('Кампании',lambda:campaigns_block(cfg,start,end))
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
    if not cfg.get('bloggers_sheet'):s+='<h2>Блогеры</h2><p class="sub warn">Таблица блогеров не подключена (секрет BLOGGERS_SHEET_ID).</p>'
    elif blog_err:s+='<h2>Блогеры</h2><p class="sub warn">Таблица блогеров временно недоступна: '+e(blog_err)+'</p>'
    else:s+=safe('Блогеры',lambda:bloggers_block(cfg,blog,start,end))
    s+='<h2>Промостраницы</h2><p class="sub">Ещё не запущены. Расход и переходы появятся здесь после запуска — по UTM-метке, которую пришлёт Ольга.</p>'
    s+=safe('Сверка заказов',lambda:reconcile_block(cfg,start,end,site_by))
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
    s+='<details class="method"><summary>Источники и методика</summary><p>Расход с НДС, показы, клики, гео и устройства — API Директа. Визиты, доход электронной коммерции, посетители по цели «Корзина» (ID 297400586) и достижения цели «Ecommerce: покупка» (ID 3090348201) — API Метрики, счётчик 90348201, без семплирования. Контекст — рекламные визиты из Яндекс Директа по автоматической атрибуции, включая «Яндекс Директ: Не определено» (визит из Директа, который Метрика не смогла связать с конкретным кликом — например, после перезагрузки открытой вкладки или пересланной ссылки). Люди в итогах считаются за весь период: сумма дневных значений может отличаться. Ноль по корзинам означает отсутствие данных по этой цели, а не подтверждённое отсутствие корзин. Блок «год к году»: отказы, глубина просмотра и время на сайте — средние значения Метрики за месяц по всем источникам. Бюджет — план из медиаплана (Google-таблица, вкладка «×2 · С комиссией»; плановые суммы с НДС и сбором 3%, без комиссии агентства), факт — расход Директа с НДС. Кампании — отчёт Директа по кампаниям, корзины, покупки и доход — конверсии целей по автоматической атрибуции. Блогеры — план из вкладки «Блогеры» медиаплана, факт из таблицы выходов (дата, блогер, площадка, формат, стоимость, статус, просмотры; комментарий — только для признака и суммы бартера); визиты из соцсетей — Метрика. Сверка заказов выполняется в браузере по загруженному файлу; заказы из Tilda автоматически в отчёт не поступают.</p></details>'
    css=(ROOT/'style.txt').read_text().replace('</style>','')
    css+=' .kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}.kpi{background:white;padding:20px;border-radius:12px}.kpi-value{font-size:26px;font-weight:650;margin:10px 0}.kpi-label,.kpi-delta{font-size:12px;color:#6b6a65}td:first-child,th:first-child{text-align:left}tfoot{font-weight:700;background:#e9e7dd}.table-wrap{overflow:auto}body{max-width:1400px;margin:auto}@media(max-width:600px){body{padding:12px}.trend-grid{grid-template-columns:1fr}}'
    css+=' .h3{margin:22px 0 8px;font-size:14px}.warn{color:#791f1f}.rec{background:white;border-radius:12px;padding:16px;margin:8px 0}.rec select{margin:4px 14px 4px 4px;max-width:220px}.rec label{font-size:13px}.chk{margin-right:12px;white-space:nowrap}#rec-out{margin-top:10px}'
    css+=' .wk-month td{font-weight:700;background:#e9edf3}.wk-month label{cursor:pointer;user-select:none;display:block}.tog::before{content:"⊟";display:inline-block;width:1.1em;color:#5f5e5a}.wk-week td:first-child{padding-left:34px}.wk-table th{white-space:normal;vertical-align:bottom;min-width:70px}.daily-tbl th{white-space:normal;vertical-align:bottom;min-width:70px}.daily-tbl td:nth-child(n+9),.daily-tbl th:nth-child(n+9){background:#eef3fa}.daily-tbl tfoot td:nth-child(n+9){background:#dfe8f4}'+wk_css
    return '<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>РЕСУРС · отчёт</title><style>'+css+'</style></head><body>'+s+'</body></html>'

LOCK_PAGE="""<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Отчёт · вход</title>
<style>body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;background:#f5f4f1;color:#1a1a19;margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center}form{background:#fff;border:1px solid #e5e3db;border-radius:12px;padding:28px;width:min(340px,90vw)}h1{font-size:18px;margin:0 0 6px}p{color:#6b6a65;font-size:13px;margin:0 0 18px}input[type=password]{width:100%;box-sizing:border-box;padding:10px 12px;border:1px solid #d8d6cc;border-radius:8px;font-size:15px}label{display:flex;gap:8px;align-items:center;font-size:13px;color:#5f5e5a;margin:12px 0 16px}button{width:100%;padding:10px;border:0;border-radius:8px;background:#1a1a19;color:#fff;font-size:15px;cursor:pointer}.err{color:#791f1f;min-height:18px;margin:10px 0 0}</style></head>
<body><form id="f"><h1>Отчёт по рекламе</h1><p>Введите пароль, чтобы открыть отчёт</p><input type="password" id="pw" autocomplete="current-password" autofocus><label><input type="checkbox" id="rm"> Запомнить на этом устройстве</label><button>Открыть</button><div class="err" id="e"></div></form>
<script>
const P=__PAYLOAD__,K='rep-key-'+P.s;
const b=x=>Uint8Array.from(atob(x),c=>c.charCodeAt(0));
async function keyFrom(pw){const m=await crypto.subtle.importKey('raw',new TextEncoder().encode(pw),'PBKDF2',false,['deriveKey']);return crypto.subtle.deriveKey({name:'PBKDF2',salt:b(P.s),iterations:P.i,hash:'SHA-256'},m,{name:'AES-GCM',length:256},true,['decrypt'])}
async function open_(k){const h=new TextDecoder().decode(await crypto.subtle.decrypt({name:'AES-GCM',iv:b(P.v)},k,b(P.c)));const d=new DOMParser().parseFromString(h,'text/html');document.replaceChild(document.importNode(d.documentElement,true),document.documentElement);document.querySelectorAll('script:not([type])').forEach(o=>{const x=document.createElement('script');x.textContent=o.textContent;o.replaceWith(x)})}
(async()=>{try{const r=localStorage.getItem(K);if(r){await open_(await crypto.subtle.importKey('raw',b(r),'AES-GCM',true,['decrypt']));}}catch(_){try{localStorage.removeItem(K)}catch(__){}}})();
document.getElementById('f').addEventListener('submit',async ev=>{ev.preventDefault();const e=document.getElementById('e');e.textContent='';try{const k=await keyFrom(document.getElementById('pw').value.trim());if(document.getElementById('rm').checked){try{const raw=new Uint8Array(await crypto.subtle.exportKey('raw',k));localStorage.setItem(K,btoa(String.fromCharCode(...raw)))}catch(_){}}await open_(k)}catch(_){e.textContent='Неверный пароль'}});
</script></body></html>"""
def protect(page,password):
    # Шифрует готовый отчёт паролем (PBKDF2-SHA256 + AES-256-GCM); расшифровка — в браузере.
    import base64,secrets as sc
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    import hashlib
    salt=hashlib.sha256(b'resurs-dashboard-90348201-v1').digest()[:16];iv=sc.token_bytes(12);it=600000
    key=PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=salt,iterations=it).derive(password.strip().encode())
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
