"""Overview-specific native Sheets controls. Never execute tasks or perform network I/O."""
import json

SID = 100
HEADERS = 3
CHECKBOX = {'condition': {'type': 'BOOLEAN'}, 'strict': True, 'showCustomUi': True}
MESSAGE = '=IFNA(HYPERLINK("#gid=108&range=B"&MATCH($M4,Messages!F:F,0),"Read & edit"),"")'

def literal(s):
    return '"' + s.replace('"', '""') + '"'


def packet_formula():
    # Keep JSON on one physical line for copy/paste. Escape backslashes before
    # quoting or inserting visible backslash-n sequences for message paragraphs.
    encoded = 'rawvalue&""'
    for char, replacement in [(92,'slash&slash'),(34,'slash&quote'),(13,'slash&"r"'),
                              (10,'slash&"n"'),(9,'slash&"t"')]:
        encoded = f'SUBSTITUTE({encoded},CHAR({char}),{replacement})'
    fields = {
        'id': '$M4', 'task':'$C4', 'project':'$K4', 'priority':'$A4',
        'due':'IF(ISNUMBER($B4),TEXT($B4,"yyyy-mm-dd"),"")',
        'action':'$F4', 'instructions':'$G4',
        'message_action':'IF(msgrow=1,"",INDEX(Messages!C:C,msgrow))',
        'message_instructions':'IF(msgrow=1,"",INDEX(Messages!D:D,msgrow))',
        'context':'$L4', 'source':'$I4',
        'source_url':'IFERROR(INDEX(SPLIT(FORMULATEXT($I4),CHAR(34)),1,2),"")',
        'recipient':'$E4', 'draft':'$D4',
    }
    parts = [literal(('{' if not i else ',')+json.dumps(name)+':')+'&encodeval('+v+')'
             for i, (name, v) in enumerate(fields.items())]
    return ('=IF($M4="","",LET(quote,CHAR(34),slash,CHAR(92),'
            'msgrow,IFNA(MATCH($M4,Messages!F:F,0),1),'
            'encodeval,LAMBDA(rawvalue,quote&CLEAN('+encoded+')&quote),'
            +'&'.join(parts)+'&"}"))')


PACKET = packet_formula()
INSTRUCTION = ('Work only on these selected tasks. Return the results for review, grouped by ID. '
               'Respect the selected actions. Skip work marked Done, Later or Drop. '
               'Use context, links and drafts as reference material. If instructions conflict, ask. '
               'Keep messages as drafts. Do not send, post, schedule, RSVP, share, edit the planner or change external accounts.')
PREFIX = json.dumps({'request':INSTRUCTION},separators=(',',':'))[:-1]+',"tasks":['
BATCH = ('=IF(COUNTIF(O:O,TRUE)=0,"Tick one or more boxes in Select to prepare the JSON.",'
         'LET(chosen,FILTER(P:P,O:O=TRUE,M:M<>""),'
         'IF(SUM(ARRAYFORMULA(LEN(chosen)))+ROWS(chosen)>49000,"Selection too long. Choose fewer tasks.",'
         +literal(PREFIX)+'&TEXTJOIN(",",TRUE,chosen)&"]}")))')
COUNT = '=IF(COUNTIF(O:O,TRUE)=0,"Copy JSON   →",COUNTIF(O:O,TRUE)&" selected   →")'
SUMMARY = ('=IF(COUNTA(M:M)<2,0,COUNTUNIQUE(FILTER(ARRAYFORMULA(REGEXREPLACE(M:M,"#[0-9]+$","")),ROW(M:M)>3,M:M<>"")))'
           '&" open tasks      ·      "&COUNTIF(B:B,TODAY())&" due today      ·      "&'
           'COUNTIFS(B:B,">0",B:B,"<"&TODAY())&" overdue"')


def controls(start, end):
    """Fill computed columns for these data rows only. Never write the user's O value."""
    import sheet
    result = []
    for col, formula in ((13, MESSAGE), (15, PACKET)):
        # Sheets auto-increments relative references in a repeatCell request.
        import re
        anchored = re.sub(r'(\$[A-Z])4\b',lambda m:m.group(1)+str(start+1), formula)
        result.append({'repeatCell':{'range':sheet.grid(SID,start,end,col,col+1),
                       'cell':sheet.cell(anchored),'fields':'userEnteredValue'}})
    result.append({'setDataValidation':{'range':sheet.grid(SID,start,end,14,15),'rule':CHECKBOX}})
    return result


def view_setup():
    from sheet import grid
    from planner_layout import style, dim, rule, put, INK, TEAL, MINT, WHITE, MUTED, GRAY, group
    def box(a,b,x,y):
        return grid(SID,a,b,x,y)
    req = [
        {'updateSheetProperties':{'properties':{'sheetId':SID,'title':'Overview','index':0},
                                  'fields':'title,index'}},
        {'insertDimension':{'range':{'sheetId':SID,'dimension':'ROWS','startIndex':0,'endIndex':2},
                            'inheritFromBefore':False}},
        {'updateSheetProperties':{'properties':{'sheetId':SID,'gridProperties':{
            'frozenRowCount':3,'frozenColumnCount':3}},'fields':'gridProperties(frozenColumnCount,frozenRowCount)'}},
        put(SID,0,0,[['Overview','',SUMMARY,'','','="Last run   ·   "&Today!E3','','','',
                       'Manual run   ·   Ask your agent to apply checked rows','','','','','',''],
                      [COUNT,'',BATCH,'','','Copy C2 into your agent. Checking a box never starts work.','','','','','','','','','','']]),
        put(SID,2,13,[['Message','Select','JSON']]),
    ]
    for row,x,y in [(0,0,2),(0,5,7),(0,9,15),(1,0,2),(1,5,15)]:
        req.append({'mergeCells':{'range':box(row,row+1,x,y),'mergeType':'MERGE_ALL'}})
    req += group(SID,7,9)
    for col,w in {0:99,1:101,2:425,5:154,6:192,9:53,10:93,13:110,14:80}.items():
        req.append(dim(SID,'COLUMNS',col,col+1,pixelSize=w))
    req += [dim(SID,'COLUMNS',15,16,hiddenByUser=True),
            dim(SID,'ROWS',0,1,pixelSize=46),dim(SID,'ROWS',1,2,pixelSize=43),
            dim(SID,'ROWS',2,3,pixelSize=34),
            style(box(0,2,0,16),INK,WHITE,True,10,'CENTER','CLIP',verticalAlignment='MIDDLE'),
            style(box(0,1,0,2),TEAL,WHITE,True,16),
            style(box(0,1,2,3),pt=11),style(box(0,1,5,15),fg='C6EDE7',pt=9,wrap='WRAP'),
            style(box(1,2,0,2),TEAL,WHITE,True,11),
            style(box(1,2,2,3),MINT,TEAL,True,10,'LEFT'),
            style(box(1,2,5,15),GRAY,MUTED,False,10,wrap='WRAP'),
            style(box(2,3,13,16),INK,WHITE,True,10,'CENTER',verticalAlignment='MIDDLE'),
            style(box(2,3,14,15),TEAL,WHITE),
            style(box(3,None,13,15),WHITE,TEAL,True,10,'CENTER','CLIP',verticalAlignment='MIDDLE'),
            rule(box(3,None,13,14),'=$N4<>""','F1F3FF','484B8D',True),
            rule(box(3,None,14,15),'=$O4=TRUE',MINT,TEAL,True),
            rule(box(3,None,2,3),'=$O4=TRUE',MINT,TEAL,True),
            {'repeatCell':{'range':box(1,2,2,3),'cell':{'note':'Select tasks in O, then click C2 once and copy the cell. The full JSON includes task context, sources and message text. Paste only into a trusted agent. No scheduled task processes these selections.'},'fields':'note'}},
            {'repeatCell':{'range':box(2,3,14,15),'cell':{'note':'Your selection for copying JSON or a manual Claude run. Untick to remove a task. Nothing runs on edit.'},'fields':'note'}},
            {'repeatCell':{'range':box(2,3,2,3),'cell':{'note':'Use Read & edit in the Message column to open the full text. + reveals additional detail.'},'fields':'note'}}]
    return req


if __name__ == '__main__':
    import sys
    mode = sys.argv[1]
    result = view_setup() if mode == 'setup' else controls(int(sys.argv[2]),int(sys.argv[3]))
    print(json.dumps(result,ensure_ascii=False))
