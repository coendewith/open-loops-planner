"""One-time Google Sheets layout for the existing Planner. Generates requests only.
See CLAUDE.md. Never replay a creation or grouping batch on an existing view.
Daily writes reconcile the six original tabs plus Messages.
"""
import json
import sys
from pathlib import Path
from sheet import cell, grid, rgb, TABS, HOW

TODAY = 107
LOOPS = 100
INK, MUTED, TEAL, MINT = '1B3442', '4B6171', '006C61', 'E3F5EF'
GRAY, LINE, WHITE, INPUT = 'EFF3F6', 'E3EBEE', 'FFFFFF', 'FFF6D8'
VIEWS = ['Due now', 'Next 7 days', 'Do now', 'Up to 15 min', 'Drafts', 'With input']
HEIGHT = 1006


def dim(sid, axis, start, end, **props):
    return {'updateDimensionProperties': {
        'range': dict(sheetId=sid, dimension=axis, startIndex=start, endIndex=end),
        'properties': props, 'fields': ','.join(props)}}


def size(sid, widths):
    return [dim(sid, 'COLUMNS', i, i+1, pixelSize=w) for i,w in enumerate(widths)]


def style(area, bg=None, fg=None, bold=None, pt=None, align=None, wrap=None, **kw):
    fmt, text = {}, {}
    if bg: fmt['backgroundColorStyle'] = {'rgbColor':rgb(bg)}
    if fg: text['foregroundColorStyle'] = {'rgbColor':rgb(fg)}
    if bold is not None: text['bold'] = bold
    if pt: text['fontSize'] = pt
    if align: fmt['horizontalAlignment'] = align
    if wrap: fmt['wrapStrategy'] = wrap
    if text: fmt['textFormat'] = text
    fmt.update(kw)
    masks = ['userEnteredFormat.'+k for k in fmt if k!='textFormat']
    masks += ['userEnteredFormat.textFormat.'+k for k in text]
    return {'repeatCell':{'range':area, 'cell':{'userEnteredFormat':fmt}, 'fields':','.join(masks)}}


def put(sid, row, col, data):
    return {'updateCells':{'range':grid(sid,row,row+len(data),col,col+len(data[0])),
          'rows':[{'values':[cell(v) for v in r]} for r in data], 'fields':'userEnteredValue'}}


def rule(area, condition, bg, fg=None, bold=False):
    f = {'backgroundColor':rgb(bg)}
    if fg: f['textFormat'] = {'foregroundColor':rgb(fg),'bold':bold}
    return {'addConditionalFormatRule':{'index':0,'rule':{'ranges':[area],'booleanRule':{
        'condition':{'type':'CUSTOM_FORMULA','values':[{'userEnteredValue':condition}]},'format':f}}}}


def link(sid, label, ref='A1'):
    return f'=HYPERLINK("#gid={sid}&range={ref}","{label}")'


# Whole columns survive deletion of the first data row in the daily Loops patch.
# Return the live physical row number alongside each result, so even two drafts
# for one loop go to their respective action dropdowns after any source sort.
QUEUE = ('=IFNA(LET('
         'msgrow,ARRAYFORMULA(IFNA(VLOOKUP(Overview!M:M,{Messages!F:F,ROW(Messages!F:F)},2,FALSE),0)),'
         'msgaction,ARRAYFORMULA(IFNA(VLOOKUP(Overview!M:M,{Messages!F:F,Messages!C:C},2,FALSE),"")),'
         'msgsteer,ARRAYFORMULA(IFNA(VLOOKUP(Overview!M:M,{Messages!F:F,Messages!D:D},2,FALSE),"")),'
         'picked,ARRAYFORMULA(IF(Overview!F:F<>"",Overview!F:F,IF(msgaction<>"",msgaction,'
         'IF(((Overview!G:G<>"")+(msgsteer<>""))>0,"Steer added","")))),'
         'SORT(FILTER({Overview!B:B,Overview!C:C,Overview!K:K,Overview!J:J,'
         'IF(msgrow>0,HYPERLINK("#gid=108&range=B"&msgrow,"Read & edit"),""),picked,'
         'ROW(Overview!M:M)},ROW(Overview!M:M)>3,Overview!M:M<>"",'
         'IF($A$5="Next 7 days",(Overview!B:B>=TODAY())*(Overview!B:B<TODAY()+7),'
         'IF($A$5="Do now",Overview!A:A="1 Do now",'
         'IF($A$5="Up to 15 min",(Overview!J:J>0)*(Overview!J:J<=15),'
         'IF($A$5="Drafts",msgrow>0,IF($A$5="With input",picked<>"",'
         '(Overview!B:B>0)*(Overview!B:B<=TODAY()))))))),1,TRUE,7,TRUE)),"")')
EDIT = ('=ARRAYFORMULA(IF(G7:G="","",HYPERLINK("#gid=100&range=F"&G7:G,"Edit →")))')
SUMMARY = ('=COUNTIF(Overview!B:B,TODAY())&" due today     ·     "&'
           'COUNTIFS(Overview!B:B,">0",Overview!B:B,"<"&TODAY())&" overdue     ·     "&'
           'TEXT(SUMIFS(Overview!J:J,Overview!B:B,">0",Overview!B:B,"<="&TODAY())/1440,"[h]""h ""mm""m""")&" total"')
NEXT = ('=IFNA(LET(upcoming,SORT(FILTER({Meetings!A:A,Meetings!B:B,Meetings!C:C,ROW(Meetings!A:A)},'
        'ROW(Meetings!A:A)>1,Meetings!E:E<>"Skip",'
        'IFERROR(Meetings!A:A+TIMEVALUE(LEFT(Meetings!B:B,5)),0)>=NOW()),1,TRUE,2,TRUE),'
        'HYPERLINK("#gid=106&range=C"&INDEX(upcoming,1,4),TEXT(INDEX(upcoming,1,1),"ddd d mmm")'
        '&"   "&LEFT(INDEX(upcoming,1,2),5)&"   ·   "&INDEX(upcoming,1,3))),"No upcoming meeting listed")')
TOTAL = ('=IF(COUNT(G7:G)=0,"No matching tasks. Choose a different view.",'
         'COUNT(G7:G)&IF(COUNT(G7:G)=1," row"," rows")&"     ·     "&'
         'TEXT(SUM(D7:D)/1440,"[h]""h ""mm""m""")&"     ·     "&COUNTIF(E7:E,"Read & edit")'
         '&IF(COUNTIF(E7:E,"Read & edit")=1," draft"," drafts"))')


def create():
    return [{'addSheet':{'properties':{'sheetId':TODAY,'title':'Today','index':0,
             'gridProperties':{'rowCount':HEIGHT,'columnCount':8,'frozenRowCount':6,'hideGridlines':True},
             'tabColorStyle':{'rgbColor':rgb(TEAL)}}}},
            {'updateSpreadsheetProperties':{'properties':{'timeZone':'Europe/Amsterdam','autoRecalc':'HOUR'},
                                            'fields':'timeZone,autoRecalc'}},
            put(TODAY,0,0,[['Today','=TODAY()',link(LOOPS,'All loops →'),'',link(108,'Messages'),link(105,'Deadlines'),'',link(103,'Guide')],
                  ['Workload',SUMMARY,'Next meeting','',NEXT,'','',''],
                  ['Apply edits','Select rows, then ask your planner agent to apply checked rows.','Last manual run','','Ready for first run','','',''],
                  ['']*8,
                  [VIEWS[0],TOTAL,'Open Read & edit for the full message. Use Edit for the task.','','','','',''],
                  ['Due','Task','Project','Min','Message','Your input','Row','Task link']]),
            put(TODAY,6,0,[[QUEUE]]),put(TODAY,6,7,[[EDIT]])]


def today_style():
    sid = TODAY
    def box(a,b,x=0,y=8):
        return grid(sid,a,b,x,y)
    req = size(sid, [126,506,118,60,109,154,50,82])
    req += [dim(sid,'COLUMNS',6,7,hiddenByUser=True)]
    req += [dim(sid,'ROWS',n,n+1,pixelSize=h) for n,h in enumerate([50,39,39,11,40,32])]
    req += [{'mergeCells':{'range':box(r,r+1,c,z),'mergeType':'MERGE_ALL'}}
            for r,c,z in [(0,2,4),(1,2,4),(1,4,8),(2,2,4),(2,4,8),(4,2,8)]]
    req += [style(box(0,6),WHITE,INK,False,10,'LEFT','CLIP',verticalAlignment='MIDDLE'),
            style(box(0,1),INK,WHITE,True,11,'CENTER'),
            style(box(0,1,0,1),TEAL,WHITE,True,17),
            style(box(0,1,1,2),pt=15,align='LEFT',numberFormat={'type':'DATE','pattern':'  dddd, d mmmm'}),
            style(box(0,1,2,8),fg='C4F1E6',pt=10),
            style(box(1,3),GRAY,MUTED),
            style(box(1,3,0,1),fg=INK,bold=True,align='CENTER'),
            style(box(1,3,2,4),fg=MUTED,bold=True,align='CENTER'),
            style(box(1,2,1,2),fg=INK,pt=11,bold=True),
            style(box(1,2,4,8),fg=TEAL,wrap='WRAP'),
            style(box(2,3),MINT,TEAL),
            style(box(2,3,1,2),bold=True), style(box(2,3,4,8),bold=True),
            style(box(4,5,0,1),TEAL,WHITE,True,11,'CENTER'),
            style(box(4,5,1,2),fg=TEAL,bold=True,pt=11),
            style(box(4,5,2,8),fg=MUTED,pt=9,wrap='WRAP'),
            style(box(5,6),GRAY,MUTED,True,10,'CENTER'),style(box(5,6,1,2),align='LEFT'),
            style(box(6,HEIGHT),WHITE,INK,False,10,'CENTER','CLIP',verticalAlignment='MIDDLE'),
            style(box(6,HEIGHT,1,2),align='LEFT',wrap='WRAP'),
            style(box(6,HEIGHT,0,1),fg=MUTED,numberFormat={'type':'DATE','pattern':'ddd d mmm'}),
            style(box(6,HEIGHT,2,3),fg=MUTED,pt=9),
            style(box(6,HEIGHT,7,8),fg=TEAL,bold=True),
            dim(sid,'ROWS',6,HEIGHT,pixelSize=47),
            rule(box(6,HEIGHT),'=AND(ISNUMBER($G7),ISEVEN(ROW()))','F5F8FA'),
            rule(box(6,HEIGHT,0,1),'=AND(ISNUMBER($A7),$A7>0,$A7<TODAY())','FDEBE6','A03523',True),
            rule(box(6,HEIGHT,4,5),'=$E7="Read & edit"','EFF1FF','48529E',True),
            rule(box(6,HEIGHT,5,6),'=$F7<>""',INPUT,'79550B',True),
            {'setDataValidation':{'range':box(4,5,0,1),'rule':{
               'condition':{'type':'ONE_OF_LIST','values':[{'userEnteredValue':s} for s in VIEWS]},
               'strict':True,'showCustomUi':True}}},
            {'repeatCell':{'range':box(4,5,0,1),'cell':{'note':
              'Due now includes overdue items. Next 7 days starts today. With input shows actions and steers in Overview and Messages. '
              'Only explicitly selected Overview rows enter a manual run.'},'fields':'note'}}]
    return req


# Width, input span (exclusive), optional groups, frozen columns, minimum row height.
# Source columns and headers keep their original positions.
LAYOUT = {
    'Loops': ([94,103,432,510,245,156,225,230,141,52,102,355,210], (5,7), [(3,5),(11,13)],3,53),
    'Meetings': ([105,105,288,160,79,156,230,360,144,210], (8,10), [(6,8)],2,55),
    'Projects': ([147,207,100,103,350,117,245,166,210], (8,9), [(6,8)],2,72),
    'Deadlines': ([105,175,530,115,264], (4,5), [],1,53),
    'Waiting': ([162,435,106,155,122,235], (4,6), [],1,70),
    'Closed': ([107,377,433,88,122,213], (4,5), [(5,6)],1,70),
    'How it works': ([185,806], None, [],0,48),
}


def group(sid,a,b):
    span = dict(sheetId=sid,dimension='COLUMNS',startIndex=a,endIndex=b)
    return [{'addDimensionGroup':{'range':span}},
            {'updateDimensionGroup':{'dimensionGroup':{'range':span,'depth':1,'collapsed':True},'fields':'collapsed'}}]


def tab(name):
    sid = LOOPS if name=='Loops' else TABS[name][0]
    widths, inputs, groups, frozen, height = LAYOUT[name]
    cols = len(widths)
    guide = name=='How it works'
    end = len(HOW) if guide else None
    def area(x=0,y=cols):
        return grid(sid,1,end,x,y)
    req = [{'updateSheetProperties':{'properties':{'sheetId':sid,'gridProperties':{
        'frozenColumnCount':frozen,'frozenRowCount':1,'hideGridlines':True}},
        'fields':'gridProperties(frozenColumnCount,frozenRowCount,hideGridlines)'}}]
    req += size(sid,widths)
    req += [dim(sid,'ROWS',0,1,pixelSize=36),
            style(grid(sid,0,1,0,cols),INK,WHITE,True,10,'LEFT','CLIP',verticalAlignment='MIDDLE'),
            style(area(),WHITE,INK,False,10,wrap='WRAP',verticalAlignment='MIDDLE')]
    if guide:
        req += [put(sid,0,0,HOW),style(area(0,1),GRAY,TEAL,True),
                style(grid(sid,3,4,0,cols),MINT,TEAL,True),
                dim(sid,'ROWS',1,end,pixelSize=height)]
        return req
    for a,b in groups: req += group(sid,a,b)
    # Limit minimum-height styling to the active region plus headroom. New data
    # inherits column formatting. Do not mark any extra rows as containing data.
    req += [dim(sid,'ROWS',1,180,pixelSize=height)]
    a,b = inputs
    req += [style(grid(sid,0,1,a,b),TEAL,WHITE,True),
            style(area(a,b),INPUT,INK),
            rule(area(a,b),'=LEN('+chr(65+a)+'2)>0','D2F2E3','0A5948',True)]
    # Band only the descriptive columns. Keep native priority and status rules.
    for x,y in {'Loops':[(2,5),(7,13)],'Meetings':[(0,4),(5,8)],'Projects':[(0,2),(3,8)],
                'Deadlines':[(0,3)],'Waiting':[(0,4)],'Closed':[(0,4)]}[name]:
        key = 'M' if name=='Loops' else 'A'
        req.append(rule(area(x,y),f'=AND(${key}2<>"",ISEVEN(ROW()))','F4F7F9'))
    if name=='Loops':
        req += [style(area(0,2),align='CENTER',pt=9),style(area(0,1),bold=True),
                style(area(3,5),wrap='CLIP',fg=MUTED),style(area(7,13),wrap='CLIP',fg=MUTED,pt=9),
                style(area(7,8),wrap='WRAP',verticalAlignment='TOP'),
                style(area(9,10),align='CENTER'),
                rule(area(1,2),'=AND(ISNUMBER($B2),$B2>0,$B2<TODAY())','FDEBE6','A03523',True),
                rule(area(1,2),'=AND(ISNUMBER($B2),$B2=TODAY())',MINT,TEAL,True),
                rule(area(2,3),'=$D2<>""','F1F3FF','384880'),
                {'repeatCell':{'range':grid(sid,0,1,2,3),'cell':{'note':
                    'Blue tasks have drafts. Open Messages to edit the text. Expand L–M for context and IDs.'},'fields':'note'}}]
    else:
        date_col = TABS[name][3]
        req += [style(area(date_col,date_col+1),fg=MUTED,pt=9,align='CENTER')]
        for c in {'Meetings':[6,7], 'Projects':[6,7], 'Waiting':[3], 'Closed':[5]}.get(name,[]):
            req.append(style(area(c,c+1),fg=MUTED,pt=9,wrap='CLIP'))
        for c in {'Meetings':[3], 'Projects':[0,4,5], 'Waiting':[1], 'Closed':[2]}.get(name,[]):
            req.append(style(area(c,c+1),pt=9))
    return req


MESSAGES = 108
MESSAGE_OPTIONS = ['Draft in Gmail','Draft in Slack','Rewrite output','Done','Done another way','Later','Drop']
MESSAGE_TIP = 'Edit the message in B and choose an action in C. Nothing runs automatically.'
RUN_TIP = 'Select rows, then ask your planner agent to apply checked rows.'


def messages():
    sid = MESSAGES
    def box(a,b,x=0,y=6):
        return grid(sid,a,b,x,y)
    req = [{'addSheet':{'properties':{'sheetId':sid,'title':'Messages','index':1,
            'gridProperties':{'rowCount':1000,'columnCount':6,'frozenRowCount':2,'hideGridlines':True},
            'tabColorStyle':{'rgbColor':rgb('5456A1')}}}}]
    req += size(sid,[250,610,165,216,81,120])
    req += [dim(sid,'COLUMNS',5,6,hiddenByUser=True),
            dim(sid,'ROWS',0,1,pixelSize=50),dim(sid,'ROWS',1,2,pixelSize=38),
            put(sid,0,0,[['Messages',MESSAGE_TIP+'\nUse Task → to select the row in Overview for JSON or a manual run.',link(LOOPS,'← Overview'),'=Today!E3',link(LOOPS,'JSON','C2'),''],
                         ['Recipient  /  topic','Message   ·   double-click to edit','Your action','Your steer','Open','ID']]),
            style(box(0,2),INK,WHITE,True,10,'LEFT','WRAP',verticalAlignment='MIDDLE'),
            style(box(0,1,0,1),'484B8D',WHITE,True,17,'CENTER'),
            style(box(0,1,1,2),fg=WHITE,bold=False),
            style(box(0,1,2,5),fg='C4F1E6',align='CENTER'),
            style(box(0,1,3,4),pt=9),
            style(box(1,2),GRAY,MUTED),
            style(box(1,2,1,4),TEAL,WHITE),
            style(box(2,None),WHITE,INK,False,10,'LEFT','WRAP',verticalAlignment='TOP'),
            style(box(2,None,0,1),'F1F3FF','394679',True),
            style(box(2,None,1,2),'FFFCF1',INK),
            style(box(2,None,2,4),INPUT,INK),
            style(box(2,None,4,5),fg=TEAL,bold=True,align='CENTER'),
            rule(box(2,None,2,4),'=LEN(C3)>0','D2F2E3','0A5948',True),
            {'setDataValidation':{'range':box(2,None,2,3),'rule':{
               'condition':{'type':'ONE_OF_LIST','values':[{'userEnteredValue':s} for s in MESSAGE_OPTIONS]},
               'strict':True,'showCustomUi':True}}},
            {'repeatCell':{'range':box(0,1,1,2),'cell':{'note':RUN_TIP+
              '. Text by itself updates the planner. Use Draft in Gmail or Draft in Slack to save a draft. '
              'For a rewrite, add your instructions in Your steer.'},'fields':'note'}}]
    return req
