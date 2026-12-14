"""Private long-range planning, meeting follow-ups and the complete done log.

All generated data lives in Records. The views own their formulas and the user
owns the selectors, search boxes and personal dates. Refreshes never touch them.
"""
import datetime
import json
from pathlib import Path
from urllib.parse import urlsplit

from sheet import cell, grid, t, rgb
from planner_layout import style, dim, size, group, put, rule, INK, TEAL, MINT, GRAY, WHITE, MUTED, INPUT

ROAD, ACTIONS, DONE, RECORDS = 109, 110, 111, 112
CAP = 5000
VIEW_ROWS = CAP + 502  # three header rows and space for 500 additional personal dates
BLOCKS = {
    'dates': (0, ['Due', 'Project', 'Deadline', 'Kind']),
    'done': (5, ['Completed', 'Project', 'Task', 'Result', 'Source']),
    'actions': (11, ['Project', 'Workstream', 'Status', 'Next step', 'Due', 'Meeting date',
                     'Meeting', 'URL', 'Scope', 'ID']),
    'projects': (22, ['Project filter']),
}


def web(url):
    if not url:
        return ''
    parts = urlsplit(url)
    return t(url) if parts.scheme in ('http', 'https') and parts.hostname and not parts.username else ''


def date(value):
    return datetime.date.fromisoformat(value).isoformat() if value else ''


def reports(data, actions):
    """Use one row per task, regardless of the number of draft messages."""
    projects = data.get('projects', {})
    def project(i):
        key = i.get('project') or 'other'
        return t(projects.get(key, key))
    items = {i['id']: i for i in data['items']}
    dates = [[date(m['date']), project(m), t(m['label']), 'Major' if m.get('key') else 'Milestone']
             for m in data.get('milestones', []) if not m.get('done')]
    dates += [[date(p['due']), project(p), t(p['part']), 'Workstream']
              for p in data.get('parts', []) if p.get('due') and p.get('stage') != 'Done']
    dates += [[date(i['due']), project(i), t(i['title']), 'Task']
              for i in items.values() if i.get('due') and i['status'] in ('open', 'blocked')
              and not i.get('at') and not i.get('agenda_date')]
    done = [[date(i['closed']), project(i), t(i['title']), t(i.get('closed_note') or ''), web(i.get('url'))]
            for i in items.values() if i['status'] == 'done']
    rows, seen = [], set()
    for a in actions:
        if not a.get('id') or a['id'] in seen or not a.get('action'):
            raise ValueError('Missing action or duplicate meeting action ID')
        seen.add(a['id'])
        loop = items.get(a.get('loop_id'), {})
        state = {'open':'Open', 'blocked':'Waiting', 'done':'Done', 'dropped':'Dropped'}.get(
            loop.get('status'), a.get('status') or 'Detected')
        if state not in ('Open','Waiting','Decision','Detected','Done','Dropped'):
            raise ValueError('Unknown meeting action status')
        owner = (a.get('owner') or '').strip()
        scope = 'Mine' if owner.casefold() == 'me' else 'Others' if owner else 'Unassigned'
        context = ('Me' if scope == 'Mine' else owner) or 'Owner unclear'
        rows.append([project(a), t(a.get('parent') or 'General'), state,
                     t(context+'  ·  '+a['action']), date(a.get('due')), date(a.get('date')),
                     t(a.get('meeting') or 'Meeting notes'), web(a.get('url')), scope, t(a['id'])])
    projects_used = {r[1] for r in dates + done} | {r[0] for r in rows}
    return {'dates':sorted(dates), 'done':sorted(done,reverse=True), 'actions':rows,
            'projects':[['All projects']]+[[p] for p in sorted(projects_used | {t(s) for s in projects.values()})]}


def collect(data, root):
    path = Path(root) / 'meeting_actions.json'
    if not path.is_file():
        raise ValueError('Missing meeting_actions.json. Restore the private file before refreshing.')
    return reports(data, json.loads(path.read_text()))


def patch(old, new, sid=RECORDS):
    """Only update changed spans. Never clear a filter, personal date or live task."""
    requests = []
    for key, (col, labels) in BLOCKS.items():
        prev = ([labels]+old[key]) if old else []
        after = [labels]+new[key]
        if max(len(prev), len(after)) > CAP:
            raise ValueError('Extend Records and the report views before writing more data')
        after += [['']*len(labels) for _ in range(len(prev)-len(after))]
        start = None
        for n in range(len(after)+1):
            changed = n < len(after) and (n >= len(prev) or prev[n] != after[n])
            if changed and start is None:
                start = n
            if start is not None and (not changed or n+1-start == 100):
                end = n+int(changed)
                requests.append(put(sid,start,col,after[start:end]))
                start = None
    return requests


# A date entered in G:J joins the same timeline instantly. No change trigger.
ROAD_FORMULA = '''=IFNA(LET(
rawdata,VSTACK(Records!A2:D,HSTACK(G4:I503,ARRAYFORMULA(IF(J4:J503="","Milestone",J4:J503)))),
dateset,CHOOSECOLS(rawdata,1),projects,CHOOSECOLS(rawdata,2),kinds,CHOOSECOLS(rawdata,4),
monday,TODAY()-WEEKDAY(TODAY(),2)+1,
found,SORT(FILTER(rawdata,ISNUMBER(dateset),CHOOSECOLS(rawdata,3)<>"",kinds<>"Done",
(($C$2="All projects")+(projects=$C$2))>0,
((($B$2="This week")*(dateset>=monday)*(dateset<monday+7))+
($B$2="This month")*(dateset>EOMONTH(TODAY(),-1))*(dateset<=EOMONTH(TODAY(),0))+
($B$2="Next 90 days")*(dateset>=TODAY())*(dateset<TODAY()+90)+($B$2="Past dates")*(dateset<TODAY())+
($B$2="All dates")+($B$2="Upcoming")*(dateset>=TODAY()))>0,
(($D$2="Major only")*(kinds="Major")+($D$2="All deadlines")+
($D$2="Tasks")*(kinds="Task")+($D$2="Workstreams")*(kinds="Workstream")+
($D$2="Milestones")*((kinds="Major")+(kinds="Milestone")))>0),1,TRUE,4,TRUE),
IF(COLUMNS(found)<2,"No matches",LET(days,CHOOSECOLS(found,1),weekstart,ARRAYFORMULA(days-WEEKDAY(days,2)+1),
HSTACK(ARRAYFORMULA(IF($A$2="By month",TEXT(days,"mmm yyyy"),"W"&TEXT(ISOWEEKNUM(days),"00")&"  ·  "&TEXT(weekstart,"d mmm"))),
found,ARRAYFORMULA(IF(days=TODAY(),"Today",IF(days=TODAY()+1,"Tomorrow",IF(days<TODAY(),"Passed","In "&(days-TODAY())&" days")))))))),"No matches")'''.replace('\n','')

DONE_FORMULA = '''=IFNA(LET(
days,Records!F2:F,projs,Records!G2:G,
found,SORT(FILTER(Records!F2:J,ISNUMBER(days),(($A$2="All time")+(days<=TODAY()))>0,(($B$2="All projects")+(projs=$B$2))>0,
(($A$2="This week")*(days>=TODAY()-WEEKDAY(TODAY(),2)+1)+($A$2="This month")*(days>EOMONTH(TODAY(),-1))+
($A$2="Last month")*(days>EOMONTH(TODAY(),-2))*(days<=EOMONTH(TODAY(),-1))+
($A$2="Last 90 days")*(days>TODAY()-90)+($A$2="All time"))>0,
ISNUMBER(FIND(LOWER($C$2),LOWER(Records!H2:H&" "&Records!I2:I&" "&projs)))),1,FALSE,2,TRUE),
found),"No matches")'''.replace('\n','')

ACTION_FORMULA = '''=IFNA(LET(
projs,Records!L2:L,states,Records!N2:N,scope,Records!T2:T,
hits,FILTER(Records!L2:U,Records!U2:U<>"",(($A$2="All projects")+(projs=$A$2))>0,
(($E$2="All workstreams")+($E$2="")+(Records!M2:M=$E$2))>0,
(($C$2="All actions")+($C$2="Mine")*(scope="Mine")+($C$2="Unassigned")*(scope="Unassigned")+
($C$2="Unresolved")*(states<>"Done")*(states<>"Dropped")+(states=$C$2))>0,
ISNUMBER(FIND(LOWER($D$2),LOWER(projs&" "&Records!M2:M&" "&Records!O2:O&" "&Records!R2:R)))),
found,IF($B$2="Newest first",SORT(hits,6,FALSE,1,TRUE),IF($B$2="By due date",
SORT(hits,5,TRUE,1,TRUE),SORT(hits,1,TRUE,2,TRUE,6,FALSE))),
found),"No matches")'''.replace('\n','')


def validation(area, choices=None):
    if choices is None:
        condition = {'type':'ONE_OF_RANGE','values':[{'userEnteredValue':'=Records!$W$2:$W$5000'}]}
    else:
        condition = {'type':'ONE_OF_LIST','values':[{'userEnteredValue':s} for s in choices]}
    return {'setDataValidation':{'range':area,'rule':{'condition':condition,'strict':True,'showCustomUi':True}}}


def note(sid,row,col,body):
    return {'repeatCell':{'range':grid(sid,row,row+1,col,col+1),'cell':{'note':body},'fields':'note'}}


def merge(sid,row,a,b):
    return {'mergeCells':{'range':grid(sid,row,row+1,a,b),'mergeType':'MERGE_ALL'}}


def view(sid, title, widths, heads, row1, row2, choices, formula, dates, height, accent):
    n=len(widths)
    def box(a,b,x=0,y=n): return grid(sid,a,b,x,y)
    req=[{'addSheet':{'properties':{'sheetId':sid,'title':title,'gridProperties':{
        'rowCount':VIEW_ROWS,'columnCount':n,'frozenRowCount':3,'hideGridlines':True},
        'tabColorStyle':{'rgbColor':rgb(accent)}}}}]
    req += size(sid,widths)
    req += [put(sid,0,0,[row1,row2,heads]),put(sid,3,0,[[formula]]),
            dim(sid,'ROWS',0,1,pixelSize=48),dim(sid,'ROWS',1,2,pixelSize=39),
            dim(sid,'ROWS',2,3,pixelSize=33),dim(sid,'ROWS',3,VIEW_ROWS,pixelSize=height),
            style(box(0,3),INK,WHITE,True,10,'LEFT','WRAP',verticalAlignment='MIDDLE'),
            style(box(0,1,0,2),accent,WHITE,True,16,'CENTER'),merge(sid,0,0,2),
            style(box(0,1,2,n),INK,'D1F3ED',True,10,'CENTER'),
            style(box(1,2),GRAY,MUTED,False,10,'LEFT','WRAP'),
            style(box(3,None),WHITE,INK,False,10,'LEFT','WRAP',verticalAlignment='MIDDLE'),
            rule(box(3,None),'=AND($A4<>"",ISEVEN(ROW()))','F3F7F9')]
    for col in dates:
        req.append(style(box(3,None,col,col+1),fg=MUTED,pt=9,align='CENTER',
                         numberFormat={'type':'DATE','pattern':'d mmm yyyy'}))
    for col,options in choices.items():
        req += [validation(box(1,2,col,col+1),options),style(box(1,2,col,col+1),MINT,TEAL,True)]
    return req


def setup(records=RECORDS, reuse=False):
    props={'sheetId':records,'title':'Records','hidden':True,
           'gridProperties':{'rowCount':CAP,'columnCount':23}}
    req=[{'updateSheetProperties':{'properties':props,'fields':'title,hidden,gridProperties(rowCount,columnCount)'}}
         if reuse else {'addSheet':{'properties':props}}]
    req += view(ROAD,'Roadmap',[145,139,195,545,140,130,130,185,445,150],
        ['Period starts','Due','Project','Deadline','Type','Timing','Your date','Project','Your milestone','Type'],
        ['Roadmap','','=COUNT(B4:B)&" dates in view"','=IFNA("Next major   ·   "&TEXT(MIN(FILTER(B4:B,E4:E="Major",B4:B>=TODAY())),"d mmm yyyy")&"   ·   "&INDEX(FILTER(C4:C,E4:E="Major",B4:B>=TODAY()),1),"No upcoming major date in view")',
         '=COUNTIF(E4:E,"Major")&" major"','','Your milestones','','',''],
        ['By week','Upcoming','All projects','Milestones','Open + to add your own dates →','','Use rows 4–503 for your own milestones. Mark Done to retire a date.','','',''],
        {0:['By week','By month'],1:['Upcoming','This week','This month','Next 90 days','Past dates','All dates'],
         2:None,3:['Milestones','Major only','All deadlines','Tasks','Workstreams']},
        ROAD_FORMULA,[1,6],52,TEAL)
    req += [merge(ROAD,0,4,6), merge(ROAD,1,4,6),merge(ROAD,0,6,10),merge(ROAD,1,6,10),
            style(grid(ROAD,0,1,6,10),TEAL,WHITE,True,12,'CENTER'),
            style(grid(ROAD,3,503,6,10),INPUT,INK),style(grid(ROAD,2,3,6,10),TEAL,WHITE),
            validation(grid(ROAD,3,503,9,10),['Milestone','Major','Done']),
            {'setDataValidation':{'range':grid(ROAD,3,503,6,7),'rule':{'condition':{'type':'DATE_IS_VALID'},'strict':True}}},
            style(grid(ROAD,3,None,0,1),fg=TEAL,bold=True,pt=9,align='CENTER'),
            rule(grid(ROAD,3,None,0,1),'=AND($A4<>"",$A4<>$A3)',MINT,TEAL,True),
            rule(grid(ROAD,3,None,3,5),'=$E4="Major"','FFF0CC','79430B',True),
            rule(grid(ROAD,3,None,5,6),'=AND(ISNUMBER($B4),$B4>=TODAY(),$B4<TODAY()+6)',MINT,TEAL,True),
            note(ROAD,1,3,'Milestones includes major dates. All deadlines also includes dated tasks and project workstreams. Personal entries stay on this tab.')]
    req += group(ROAD,6,10)
    req += view(ACTIONS,'Meeting actions',[164,182,135,474,100,107,202],
        ['Project','Workstream','Status','Next step  ·  owner first','Due','Meeting date','Meeting  ↗'],
        ['Meeting actions','','=COUNTA(Records!U2:U)&" actions"','=IF(A4="No matches","No matches",COUNTA(D4:D)&" in view     ·     "&COUNTIF(C4:C,"Detected")&" to review")',
         'Detected means the action still needs review.','',''],
        ['All projects','By project','All actions','','All workstreams','','Search in D2 for a name or topic.'],
        {0:None,1:['By project','Newest first','By due date'],2:['All actions','Unresolved','Mine','Unassigned','Open','Detected','Decision','Waiting','Done','Dropped']},
        ACTION_FORMULA,[4,5],67,'4C4985')
    req += [merge(ACTIONS,0,4,7),
            style(grid(ACTIONS,1,2,3,4),INPUT,INK,True),
            style(grid(ACTIONS,3,None,0,1),fg='474483',bold=True,pt=9),
            style(grid(ACTIONS,3,None,1,2),fg=MUTED,pt=9),
            style(grid(ACTIONS,3,None,6,7),fg='474483',pt=9),
            note(ACTIONS,1,3,'Type part of an action, owner, project or meeting name. Delete the search text to show all matching actions.'),
            note(ACTIONS,2,2,'A detection is evidence from meeting notes. A linked task uses its current planner status. Selecting a filter never starts work.')]
    for value,bg,fg in [('Done',MINT,TEAL),('Dropped','E6E9EB',MUTED),('Open','E7E7FC','484183'),
                        ('Waiting','FFF1D1','815015'),('Decision','F9E4DC','9A4129')]:
        req.append(rule(grid(ACTIONS,3,None,2,3),'=$C4="'+value+'"',bg,fg,True))
    req += view(DONE,'Completed',[148,195,412,476,101],['Completed','Project','Task','Result','Source'],
        ['Completed','','=COUNT(Records!F2:F)&" completed   ·   "&COUNT(A4:A)&" in view"',
         '=COUNTIFS(Records!F2:F,">="&TODAY()-WEEKDAY(TODAY(),2)+1,Records!F2:F,"<="&TODAY())&" this week      ·      "&COUNTIFS(Records!F2:F,">"&EOMONTH(TODAY(),-1),Records!F2:F,"<="&TODAY())&" this month"',''],
        ['All time','All projects','','Search in C2 for a task or result. Dropped tasks are excluded.',''],
        {0:['All time','This week','This month','Last month','Last 90 days'],1:None},
        DONE_FORMULA,[0],84,'24664F')
    req += [merge(DONE,0,3,5),merge(DONE,1,3,5),style(grid(DONE,1,2,2,3),INPUT,INK,True),
            style(grid(DONE,3,None,0,1),fg=TEAL,bold=True), style(grid(DONE,3,None,3,4),fg=MUTED,pt=9),
            style(grid(DONE,3,None,4,5),fg=TEAL,bold=True,pt=9,align='CENTER'),
            note(DONE,1,2,'Type a word or phrase. Clear the search text to show the full log.')]
    return req + link_columns() + workstream_filter()


def link_columns():
    # Links created inside SORT/HSTACK lose their hyperlinks. Keep the sorted
    # source in hidden columns, then create a native link per displayed row.
    out = []
    for sid,n,width,formula,projection,link in [
        (ACTIONS,7,10,ACTION_FORMULA,'=ARRAYFORMULA(H4:M)',
         '=IF(N4="","",IF(O4="",N4,HYPERLINK(O4,N4)))'),
        (DONE,5,5,DONE_FORMULA,'=ARRAYFORMULA(F4:I)',
         '=IF(J4="","",HYPERLINK(J4,"Source ↗"))')]:
        out += [{'appendDimension':{'sheetId':sid,'dimension':'COLUMNS','length':width}},
                dim(sid,'COLUMNS',n,n+width,hiddenByUser=True),
                put(sid,3,n,[[formula]]),put(sid,3,0,[[projection]]),
                {'repeatCell':{'range':grid(sid,3,VIEW_ROWS,n-1,n),
                               'cell':cell(link),'fields':'userEnteredValue'}}]
    return out


def workstream_filter():
    # Keep only workstreams that belong to the chosen project in the menu.
    choices = ('=IFNA(VSTACK("All workstreams",SORT(UNIQUE(FILTER(Records!M2:M,'
               'Records!M2:M<>"",(($A$2="All projects")+(Records!L2:L=$A$2))>0)))),"")')
    area = grid(ACTIONS,1,2,4,6)
    return [
        {'appendDimension':{'sheetId':ACTIONS,'dimension':'COLUMNS','length':1}},
        dim(ACTIONS,'COLUMNS',17,18,hiddenByUser=True),
        put(ACTIONS,0,17,[[choices]]),
        merge(ACTIONS,1,4,6),
        style(area,MINT,TEAL,True),
        {'setDataValidation':{'range':area,'rule':{'condition':{'type':'ONE_OF_RANGE',
            'values':[{'userEnteredValue':"='Meeting actions'!$R$1:$R$5000"}]},
            'strict':True,'showCustomUi':True}}},
        note(ACTIONS,1,4,'Choose a project in A2, then one of its workstreams here. Reset to All workstreams to see every branch.'),
    ]
