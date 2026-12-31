"""Vitrine de mercado do GreenSinalPro. Não calcula palpites nem envia Telegram."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from pathlib import Path
import json, math, os, re, time, unicodedata
TZ=ZoneInfo("America/New_York")
BASE="https://v3.football.api-sports.io/"
MARKETS=("home","draw","away","btts","over25")
# A vitrine é editorial: diferente das dez ligas do robô de análise.
# Nomes exatos de ligas, com países; não confundir competições juvenis.
LEAGUES={
"england":{"premier league":3,"championship":1},
"spain":{"la liga":3},"italy":{"serie a":3},
"germany":{"bundesliga":3},"france":{"ligue 1":3},
"portugal":{"primeira liga":2},"netherlands":{"eredivisie":2},
"turkey":{"super lig":2},"turkiye":{"super lig":2},
"belgium":{"jupiler pro league":2,"pro league":2,"division 1a":2},
"scotland":{"premiership":2},"brazil":{"serie a":3,"serie b":1},
"argentina":{"liga profesional argentina":2},"saudi arabia":{"pro league":2},
"world":{"uefa champions league":4,"uefa europa league":3,"copa libertadores":4,"uefa europa conference league":2,"uefa conference league":2},
}
def norm(value):
    result=''.join(c for c in unicodedata.normalize("NFKD",str(value or "").lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9 ]"," ",result).split())
def club(value):
    x=norm(value)
    # Remove only known standalone abbreviation words, not words inside a name.
    x=" ".join(w for w in x.split() if w not in {"fc","cf","ac","afc","sc","rcd","ud","bsc","club"})
    return {"espanyol barcelona":"espanyol","internazionale":"inter","inter milan":"inter","paris sg":"paris saint germain","psg":"paris saint germain","sporting lisbon":"sporting cp","hertha bsc":"hertha"}.get(x,x)
BIG={club(n) for n in ["Arsenal","Liverpool","Manchester City","Manchester United","Chelsea","Tottenham","Newcastle","Aston Villa","Barcelona","Real Madrid","Atletico Madrid","Bayern Munich","Borussia Dortmund","Bayer Leverkusen","Paris Saint Germain","Paris SG","Marseille","Monaco","Inter","Inter Milan","Milan","Juventus","Roma","Napoli","Benfica","FC Porto","Sporting CP","Sporting Lisbon","Ajax","PSV Eindhoven","PSV","Feyenoord","Galatasaray","Fenerbahce","Besiktas","Club Brugge","Brugge","Anderlecht","Genk","Union St Gilloise","Union Saint Gilloise","Celtic","Rangers","Flamengo","Palmeiras","Corinthians","Sao Paulo","Fluminense","Botafogo","Santos","Gremio","Internacional","Atletico Mineiro","River Plate","Boca Juniors","Al Nassr","Al Hilal","Al Ittihad"]}
MID={club(n) for n in ["Leeds United","Everton","Brighton","West Ham","Crystal Palace","Fulham","Nottingham Forest","Brentford","Espanyol","Real Sociedad","Athletic Bilbao","Athletic Club","Valencia","Real Betis","Sevilla","Villarreal","Rayo Vallecano","Genoa","Fiorentina","Lazio","Atalanta","Torino","Standard Liege","Gent","Antwerp","AZ Alkmaar","Braga","Vitoria Guimaraes","Trabzonspor","Aberdeen","Hearts"]}
DERBIES={frozenset([club(a),club(b)]) for a,b in [
    ("Barcelona","Espanyol"),("Real Madrid","Atletico Madrid"),("Real Madrid","Barcelona"),
    ("Rayo Vallecano","Atletico Madrid"),("Valencia","Levante"),("Real Betis","Sevilla"),
    ("Arsenal","Tottenham"),("Liverpool","Everton"),("Manchester City","Manchester United"),
    ("Milan","Inter"),("Inter Milan","Milan"),("Roma","Lazio"),("Celtic","Rangers"),
    ("Benfica","Sporting CP"),("Benfica","Porto"),("Feyenoord","Ajax"),
    ("Galatasaray","Fenerbahce"),("Club Brugge","Anderlecht"),("Flamengo","Fluminense"),
    ("Corinthians","Palmeiras"),("Boca Juniors","River Plate")]}
def dt(v):
    try:
        x=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        return x if x.tzinfo else None
    except (ValueError,TypeError):return None
def odd(v):
    try:
        x=float(str(v).replace(",","."))
        return x if math.isfinite(x) and x>1 else None
    except (TypeError,ValueError):return None
def score(j):
    l=j.get("league",{});w=LEAGUES.get(norm(l.get("country")),{}).get(norm(l.get("name")))
    if w is None:return None
    h=club(j.get("teams",{}).get("home",{}).get("name"))
    a=club(j.get("teams",{}).get("away",{}).get("name"))
    if not h or not a:return None
    derby=frozenset([h,a]) in DERBIES
    named=sum(x in BIG for x in (h,a))
    mid=sum(x in MID for x in (h,a))
    # Não completar três espaços com partidas aleatórias.
    if not (derby or named or (w>=2 and mid==2)):return None
    return (20*derby+6*named+2*mid+w, "CLÁSSICO" if derby else "DESTAQUE")
def chooser(games,now):
    byday={}; seen=set()
    for j in games:
        f=j.get("fixture",{});fid=f.get("id");when=dt(f.get("date"))
        if not fid or fid in seen or not when or when<=now or f.get("status",{}).get("short")!="NS":continue
        v=score(j)
        if v is None:continue
        seen.add(fid)
        byday.setdefault(when.astimezone(TZ).date(),[]).append((v[0],when,fid,v[1],j))
    result=[]
    for day,values in sorted(byday.items()):
        for _,_,_,badge,j in sorted(values,key=lambda x:(-x[0],x[1],x[2]))[:3]:result.append((j,badge))
    return result
def market(name,value):
    n=norm(name);v=str(value or "").strip().lower()
    if n=="match winner" and v in {"home","draw","away"}:return v
    if n in {"both teams score","both teams to score"} and v=="yes":return "btts"
    if n=="goals over under" and v=="over 2.5":return "over25"
    return None
def market_prices(raw,fid,now):
    # One quote per bookmaker/market; maximum = published price, never a predicted probability.
    samples={m:{} for m in MARKETS};updates=[]
    for block in raw or []:
        if block.get("fixture",{}).get("id")!=fid:continue
        u=dt(block.get("update"))
        if not u or not timedelta(minutes=-2)<=now-u<=timedelta(hours=12):continue
        updates.append(u)
        for b in block.get("bookmakers",[]):
            book=b.get("id") or str(b.get("name") or "").strip()
            if not book:continue
            for bet in b.get("bets",[]):
                for v in bet.get("values",[]):
                    k=market(bet.get("name"),v.get("value"))
                    o=odd(v.get("odd"))
                    if k and o is not None and v.get("suspended") is not True:
                        old=samples[k].get(book)
                        if old is None or u>=old[1]: samples[k][book]=(o,u)
    out={}
    for k,v in samples.items():
        if not v:out[k]={"value":None,"count":0,"provider_update_at":None};continue
        best=max(v.values(),key=lambda p:p[0])
        out[k]={"value":best[0],"count":len(v),"provider_update_at":best[1].isoformat()}
    return out
class API:
    def __init__(self,key):
        if not key: raise RuntimeError("API_FOOTBALL_KEY ausente")
        self.key=key;self.requests=0;self.remaining=None;self.failures=[];self.halt=False
    def get(self,endpoint,**params):
        # Normal run: 3 calendar queries + at most 9 odds requests; stop on rate/access error.
        if self.halt or self.requests>=12 or (self.remaining is not None and self.remaining<=5):
            self.failures.append("Limite de segurança.");return None
        self.requests+=1
        try:
            req=Request(BASE+endpoint+"?"+urlencode(params),headers={"x-apisports-key":self.key})
            with urlopen(req,timeout=20) as r:
                remaining=r.headers.get("x-ratelimit-requests-remaining")
                if remaining is not None and remaining.isdigit():self.remaining=int(remaining)
                p=json.load(r)
            if p.get("errors"):
                self.failures.append(f"{endpoint}: provedor retornou erro")
                self.halt=True;return None
            if int(p.get("paging",{}).get("total",1))>1:
                self.failures.append(f"{endpoint}: paginação incompleta")
                return None
            if not isinstance(p.get("response"),list):return None
            return p["response"]
        except HTTPError as e:
            self.failures.append(f"{endpoint}: HTTP {e.code}")
            if e.code in (401,403,429):self.halt=True
            return None
        except (URLError,TimeoutError,OSError,ValueError,TypeError):
            self.failures.append(f"{endpoint}: falha de consulta")
            self.halt=True
            return None
        finally:
            # avoids burst requests; no retries on access denial or rate limit.
            time.sleep(1.5)
def team_obj(t):
    name=str(t.get("name",""));alias="".join(x[0] for x in name.split() if x)[:3].upper()
    if len(alias)<2:alias=name[:3].upper()
    logo=t.get("logo")
    if not isinstance(logo,str) or not re.fullmatch(r"https://media\.api-sports\.io/football/teams/\d+\.png",logo):logo=None
    return {"name":name,"alias":alias,"logo":logo}
def generate(api,now):
    cards=[];days=[];today=now.astimezone(TZ).date()
    # Complete the agenda and odds for each day before querying a later date.
    # Preserve the existing request cap and stop on provider access/rate errors.
    seen=set()
    for i in range(3):
        day=(today+timedelta(days=i)).isoformat()
        res=api.get("fixtures",date=day,timezone="America/New_York")
        if res is None:
            break
        days.append(day)
        for j,badge in chooser(res,now):
            f=j["fixture"];fid=f["id"]
            if fid in seen:continue
            seen.add(fid)
            raw=None if getattr(api,"halt",False) else api.get("odds",fixture=fid)
            consult=datetime.now(timezone.utc)
            prices=market_prices(raw,fid,consult)
            cards.append({"id":fid,"league":j["league"]["name"],"scheduled":f["date"],"status":"scheduled",
                          "venue":(f.get("venue") or {}).get("name"),"badge":badge,
                          "home":team_obj(j["teams"]["home"]),"away":team_obj(j["teams"]["away"]),
                          "odds":prices,"odds_consulted_at":consult.isoformat() if raw is not None else None,
                          "odds_provider":"API-Football • maior cotação na amostra",
                          "source_url":"https://www.api-football.com/documentation-v3"})
            # Preserve known fixture metadata; no more network requests after refusal.
        if getattr(api,"halt",False):break
    complete=sum(all(c["odds"][m]["value"] is not None for m in MARKETS) for c in cards)
    return {"schema_version":2,"mode":"market","updated_at":datetime.now(timezone.utc).isoformat(),
            "provider":"API-Football • maior cotação na amostra","cards":cards,
            "days_checked":days,"requests":api.requests,
            "coverage":"complete" if len(days)==3 and complete==len(cards) else "partial",
            "cards_complete_odds":complete,"failures":api.failures}
if __name__=="__main__":
    api=API(os.getenv("API_FOOTBALL_KEY","").strip())
    result=generate(api,datetime.now(timezone.utc))
    if not result["days_checked"]:
        raise SystemExit("Nenhuma agenda consultada; preservando arquivo anterior, que expirará na vitrine.")
    dest=Path("destaques.json");tmp=dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8");tmp.replace(dest)
    print("Destaques:",len(result["cards"]),"; consultas:",api.requests,"; cobertura:",result["coverage"])
