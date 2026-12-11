"""Original procedural micro-cases with independent, exhaustive validators."""
import hashlib
import json
import random
import string
from datetime import date, timedelta

WORDS = ['ARCHIVE','WITNESS','DOSSIER','LANTERN','COMPASS','FOOTPRINT','EVIDENCE','KEYHOLE','NOTEBOOK','ENVELOPE','CABINET','LOCKBOX','PASSPORT','NEGATIVE','TELEGRAM','BLUEPRINT','RECEIPT','CIPHER','SUSPECT','ALIBI','SIGNAL','VAULT','LEDGER','TOKEN','SEAL','TICKET','CAMERA','RIBBON']
PLACES = ['station','museum','observatory','library','theater','harbor','gallery','archive','hotel','workshop','conservatory','clock tower','bookshop','lighthouse']
NAMES = ['Ada','Blair','Cleo','Dev','Ellis','Finn','Gray','Harper','Iris','Jules','Kit','Lane']
DIRECTIONS = [(r,c) for r in (-1,0,1) for c in (-1,0,1) if (r,c)!=(0,0)]

def fingerprint(p):
    # Renaming a case/location does not make a repeated puzzle original.
    fields={'wordsearch':('kind','grid','word'),'cipher':('kind','plain','shift'),'deduction':('kind','suspects','clues')}[p['kind']]
    return hashlib.sha256(json.dumps({k:p[k] for k in fields}, sort_keys=True).encode()).hexdigest()

def occurrences(grid, word):
    n=len(grid); out=[]
    for r in range(n):
        for c in range(n):
            for dr,dc in DIRECTIONS:
                cells=[(r+i*dr,c+i*dc) for i in range(len(word))]
                if all(0<=a<n and 0<=b<n for a,b in cells) and ''.join(grid[a][b] for a,b in cells)==word:
                    out.append(cells)
    return out

def validate(p):
    if p['kind']=='wordsearch':
        assert len(p['grid'])==9 and all(len(row)==9 and row.isalpha() and row.isupper() for row in p['grid'])
        paths=occurrences(p['grid'],p['word'])
        assert len(paths)==1, 'Word must have exactly one occurrence'
        assert [list(x) for x in paths[0]]==p['path']
        r,c=paths[0][0]; er,ec=paths[0][-1]
        assert p['answer']==f"{p['word']}: row {r+1}, column {c+1} to row {er+1}, column {ec+1}."
    elif p['kind']=='cipher':
        decoded=''.join(chr((ord(c)-65-p['shift'])%26+65) if c in string.ascii_uppercase else c for c in p['encoded'])
        assert decoded==p['plain'] and 1<=p['shift']<=25
        assert p['answer']==p['plain']
    elif p['kind']=='deduction':
        # Each pair is a badge's color and symbol; the reader gets two independent clues.
        hits=[name for name,color,symbol in p['suspects'] if color==p['clues'][0] and symbol==p['clues'][1]]
        assert hits==[p['answer']], 'Evidence must identify one and only one badge'
        assert sum(color==p['clues'][0] for _,color,_ in p['suspects'])>=2
        assert sum(symbol==p['clues'][1] for _,_,symbol in p['suspects'])>=2
        assert len({name for name,_,_ in p['suspects']})==4
    else:
        raise AssertionError('Unknown puzzle type')
    return True

def make(week, index, attempt=0):
    rng=random.Random(f'casecipher-v1:{week}:{index}:{attempt}')
    kind=['wordsearch','cipher','deduction'][index%3]
    p={'id':f'CC-{week.replace("-","")}-{index+1:02d}', 'week':week,'kind':kind,'variant':index%2,'place':rng.choice(PLACES)}
    if kind=='wordsearch':
        word=rng.choice(WORDS); n=9
        while True:
            dr,dc=rng.choice(DIRECTIONS); r=rng.randrange(n); c=rng.randrange(n)
            cells=[(r+i*dr,c+i*dc) for i in range(len(word))]
            if not all(0<=a<n and 0<=b<n for a,b in cells): continue
            grid=[[rng.choice(string.ascii_uppercase) for _ in range(n)] for _ in range(n)]
            for (a,b),ch in zip(cells,word): grid[a][b]=ch
            grid=[''.join(row) for row in grid]
            if len(occurrences(grid,word))==1: break
        p.update(word=word,grid=grid,path=[list(x) for x in cells],answer=f'{word}: row {r+1}, column {c+1} to row {cells[-1][0]+1}, column {cells[-1][1]+1}.')
    elif kind=='cipher':
        plain=f'{rng.choice(["CHECK","OPEN","FIND","READ"])} THE {rng.choice(WORDS)}'; shift=rng.randint(1,25)
        encoded=''.join(chr((ord(c)-65+shift)%26+65) if c in string.ascii_uppercase else c for c in plain)
        p.update(plain=plain,shift=shift,encoded=encoded,answer=plain)
    else:
        names=rng.sample(NAMES,4); colors=rng.sample(['blue','red','green','gold','white','black'],2); symbols=rng.sample(['star','moon','key','leaf','bird','sun'],2)
        suspects=[[names[i],colors[i//2],symbols[i%2]] for i in range(4)]; pick=rng.choice(suspects); rng.shuffle(suspects)
        p.update(suspects=suspects,clues=pick[1:],answer=pick[0])
    validate(p)
    return p

def week_start(day=None):
    day=day or date.today()
    return (day-timedelta(days=day.weekday())).isoformat()

def caption(p, service):
    hook={'wordsearch':f"Find {p.get('word','')} in the evidence grid.",'cipher':'Decode the intercepted message.','deduction':'Which badge matches BOTH clues?'}[p['kind']]
    return f"{hook} Pause to solve, then watch the answer. Original fictional mini-case; not a book excerpt. Play more: https://casecipherstudio.com/?utm_source={service}&utm_medium=organic_social&utm_campaign=weekly_cases&utm_content={p['id']} #DetectivePuzzle #CaseCipher #{p['id'].replace('-','')}"
