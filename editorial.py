"""Señales editoriales locales, con procedencia y sin llamadas a servicios."""
from collections import Counter
from itertools import combinations
import json
import re
import unicodedata


def tokens(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"[a-z]{2,}", "".join(c for c in plain if not unicodedata.combining(c)))


LAUGHTER = re.compile(r"(?:ja){2,}|(?:je){2,}|(?:ji){2,}|risas?|😂|🤣", re.I)
ALIASES = {"westcol":"Westcol", "chanty":"Chanty", "lonche":"Lonche", "wilito":"Wilito",
           "willito":"Wilito", "samulx":"Sami", "sami":"Sami", "leandro":"Leandro", "ganga":"La Ganga"}
PEOPLE = set(ALIASES)
STOP = set("para como pero porque este esta cuando esto todo todos desde ellos tiene tienen mucho siempre quien solo hace nada aqui jajaja".split())


def comment_items(node):
    if isinstance(node, dict):
        for key, val in node.items():
            if key.lower() in {"comments","comentarios","top_comments","popular_comments","comentarios_populares","comentarios_destacados","topcomments"}:
                if isinstance(val, list):
                    yield from val
                elif isinstance(val, dict):
                    yield from comment_items(val)
            elif isinstance(val, (dict,list)):
                yield from comment_items(val)
    elif isinstance(node, list):
        for item in node:
            yield from comment_items(item)


def community(db):
    db.execute("""CREATE TABLE IF NOT EXISTS community_topics(term TEXT PRIMARY KEY,
        references_count INTEGER, comments_count INTEGER, likes INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS community_evidence(term TEXT, digest TEXT, PRIMARY KEY(term,digest))""")
    db.execute("CREATE TABLE IF NOT EXISTS community_aliases(alias TEXT PRIMARY KEY, name TEXT, source TEXT)")
    db.executemany("INSERT OR IGNORE INTO community_aliases VALUES(?,?,?)",
                   [(alias,name,"Contexto histórico del proyecto") for alias,name in ALIASES.items()])
    db.execute("""CREATE TABLE IF NOT EXISTS community_comentions(
        digest TEXT, first_name TEXT, second_name TEXT, PRIMARY KEY(digest,first_name,second_name))""")
    db.execute("CREATE TABLE IF NOT EXISTS phrase_evidence(phrase TEXT,digest TEXT,PRIMARY KEY(phrase,digest))")
    db.execute("CREATE TABLE IF NOT EXISTS phrase_counts(phrase TEXT PRIMARY KEY,n_comments INTEGER)")
    db.execute("DELETE FROM phrase_counts")
    db.execute("DELETE FROM phrase_evidence")
    db.execute("DELETE FROM community_comentions")
    db.execute("DELETE FROM community_evidence")
    db.execute("DELETE FROM community_topics")
    docs, counts, likes = {}, Counter(), Counter()
    seen = set()
    pairs = set()
    phrases = {}
    phrase_counts=Counter()
    for digest, member, body in db.execute("SELECT digest,member,record_json FROM reference_links WHERE digest IS NOT NULL"):
        data = json.loads(body)
        items = data if isinstance(data,list) and re.search(r'comment|comentario',member,re.I) else comment_items(data)
        for item in items:
            if isinstance(item,str):
                item = {"text":item}
            if not isinstance(item,dict):
                continue
            text = item.get("text") or item.get("texto") or item.get("comment") or item.get("comentario")
            if not isinstance(text,str) or not text.strip():
                continue
            key = (digest, str(item.get("cid") or item.get("id") or text.strip().casefold()))
            if key in seen:
                continue
            seen.add(key)
            try:
                weight = max(0,int(item.get("digg_count",item.get("likes",0)) or 0))
            except (ValueError,TypeError):
                weight = 0
            terms = {t for t in tokens(re.sub(r"@\w+|https?://\S+", "", text)) if len(t)>=4 and t not in STOP}
            words=tokens(re.sub(r"@\w+|https?://\S+", "", text))
            comment_phrases=set()
            for width in (2,3):
                for i in range(len(words)-width+1):
                    phrase=words[i:i+width]
                    if any(w in terms for w in phrase):
                        comment_phrases.add(" ".join(phrase))
            phrase_counts.update(comment_phrases)
            for phrase in comment_phrases:
                phrases.setdefault(phrase,set()).add(digest)
            mentioned = sorted({ALIASES[t] for t in terms if t in ALIASES})
            pairs.update((digest,a,b) for a,b in combinations(mentioned,2))
            if LAUGHTER.search(text):
                terms.add("risa")
            for term in terms:
                docs.setdefault(term,set()).add(digest)
                counts[term] += 1
                likes[term] += weight
    db.executemany("INSERT INTO phrase_counts VALUES(?,?)",((p,phrase_counts[p]) for p,ds in phrases.items() if len(ds)>=2))
    db.executemany("INSERT INTO phrase_evidence VALUES(?,?)",((p,d) for p,ds in phrases.items() if len(ds)>=2 for d in ds))
    db.executemany("INSERT INTO community_comentions VALUES(?,?,?)",sorted(pairs))
    db.executemany("INSERT INTO community_topics VALUES(?,?,?,?)",
                   [(t,len(ds),counts[t],likes[t]) for t,ds in docs.items()])
    db.executemany("INSERT INTO community_evidence VALUES(?,?)", ((t,d) for t,ds in docs.items() for d in ds))
    return len(seen), len(docs)


def topics(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='community_topics'").fetchone():
        return {r[0] for r in db.execute("SELECT term FROM community_topics WHERE references_count>=2")}
    return set()


def classify(rows, speech):
    history = Counter((zone," ".join(tokens(text))) for row in rows for zone,text in row["text"].items())
    labels = []
    for row in rows:
        sec = row["second"]
        spoken = set(tokens(" ".join(s["text"] for s in speech if s["start"]-0.5 <= sec <= s["end"]+0.5)))
        for zone, text in row["text"].items():
            words = tokens(text)
            overlap = len(set(words)&spoken)/max(1,len(set(words)))
            repeated = history[zone," ".join(words)] >= 2
            if len(set(words))>=2 and overlap>=.65:
                role = "subtítulo probable"
            elif zone=="superior" and repeated and len(words)>=2:
                role = "texto superior candidato a meme"
            else:
                role = "rótulo sin clasificar"
            labels.append(dict(second=sec,zone=zone,text=text,role=role,agreement=round(overlap,2)))
    return labels


def signals(start, end, segments, terms, av, reaction):
    selected = [s for s in segments if s["start"]<end and s["end"]>start]
    if not selected:
        return float(av), {}, ""
    quote = " ".join(s["text"] for s in selected)
    words = set(tokens(quote))
    conversation = min(1,sum(min(end,s["end"])-max(start,s["start"]) for s in selected)/(end-start))
    humor = float(bool(LAUGHTER.search(quote) or re.search(r"\b(chiste|broma|charro)\b", quote,re.I)))
    context = min(1,len(words & (terms | PEOPLE))/2)
    metrics = dict(audiovisual=float(av),conversacion=conversation,humor=humor,reaccion=float(reaction),contexto=context)
    score = .62*av + .13*conversation + .10*humor + .08*reaction + .07*context
    # Favor a line grounded in recurring community vocabulary, then a late payoff.
    lines=[s["text"].strip() for s in selected if len(tokens(s["text"]))>=2]
    line=max(reversed(lines),key=lambda t:(len(set(tokens(t)) & terms),bool(LAUGHTER.search(t))),default="")
    subject=line.strip("¿?¡!.")
    metrics["terminos_referencia"]=sorted(set(tokens(line)) & terms)
    phrase = ""
    if subject:
        words = subject.split()
        subject = " ".join(words[:12]) + ("…" if len(words)>12 else "")
        if "?" in line:
            phrase = f'La pregunta que soltaron: «{subject}»'
        else:
            phrase = f'El parcero lo resumió así: «{subject}»' if humor and metrics['terminos_referencia'] else f'Cuando tu parcero suelta «{subject}»' if humor else f'En plena charla: «{subject}»'
    return float(score), metrics, phrase
