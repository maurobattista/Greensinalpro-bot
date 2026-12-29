import json
import os
from datetime import datetime, timezone
import requests

TG_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].strip()
TG_CHAT = os.environ["TELEGRAM_CHAT_ID"].strip()
API_KEY = os.environ["API_FOOTBALL_KEY"].strip()

TOP10_LIGAS = {39, 140, 135, 78, 61, 2, 71, 13, 88, 94}
ODD_MIN = 1.45
ODD_MAX = 1.65
HEADERS = {"x-apisports-key": API_KEY}
BASE = "https://v3.football.api-sports.io"


def enviar_telegram(texto: str):
    r = requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        json={"chat_id": TG_CHAT, "text": texto},
        timeout=20,
    )
    print("Telegram:", r.status_code, "OK" if r.ok else r.text)


def buscar_jogos_hoje():
    hoje = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    r = requests.get(f"{BASE}/fixtures", headers=HEADERS, params={"date": hoje}, timeout=20)
    r.raise_for_status()
    todos = r.json().get("response", [])
    return hoje, [j for j in todos if j["league"]["id"] in TOP10_LIGAS]


def buscar_sinais_faixa(fixture_id: int):
    r = requests.get(f"{BASE}/odds", headers=HEADERS, params={"fixture": fixture_id}, timeout=20)
    if not r.ok:
        return [], []
    simples, pernas_dupla = [], []
    for item in r.json().get("response", []):
        for bm in item.get("bookmakers", [])[:1]:
            for bet in bm.get("bets", []):
                nome_bet = bet.get("name", "")
                if not any(k in nome_bet for k in ("Goals Over/Under", "Corners", "Cards")):
                    continue
                for v in bet.get("values", []):
                    try:
                        odd = float(v["odd"])
                    except Exception:
                        continue
                    label = f"{nome_bet}: {v['value']}"
                    if ODD_MIN <= odd <= ODD_MAX:
                        simples.append((label, odd))
                    elif 1.20 <= odd <= 1.35:
                        pernas_dupla.append((label, odd))
    return simples, pernas_dupla


def salvar_json(hoje, jogos, sinais_lista):
    payload = {
        "atualizado_em": datetime.now(timezone.utc).isoformat(),
        "data": hoje,
        "total_jogos_top10": len(jogos),
        "jogos": [
            {
                "liga": j["league"]["name"],
                "casa": j["teams"]["home"]["name"],
                "fora": j["teams"]["away"]["name"],
                "horario": j["fixture"]["date"],
                "status": j["fixture"]["status"]["short"],
            }
            for j in jogos[:10]
        ],
        "sinais": sinais_lista,
    }
    with open("sinais.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("sinais.json salvo com", len(payload["jogos"]), "jogos e", len(sinais_lista), "sinais")


def main():
    hoje, jogos = buscar_jogos_hoje()
    sinais_msg = []
    sinais_json = []
    dupla_candidatas = []

    for j in jogos[:4]:
        fid = j["fixture"]["id"]
        nome_jogo = f"{j['teams']['home']['name']} x {j['teams']['away']['name']} ({j['league']['name']})"
        simples, pernas = buscar_sinais_faixa(fid)
        if simples:
            label, odd = simples[0]
            sinais_json.append({
                "tipo": "Simples",
                "liga": j["league"]["name"],
                "jogo": f"{j['teams']['home']['name']} x {j['teams']['away']['name']}",
                "mercado": label,
                "odd": round(odd, 2),
                "gestao": "1% da banca",
            })
            sinais_msg.append(
                f"🟢 GreenSinalPro | PRÉ-JOGO (Entrada Simples)\n"
                f"Jogo: {nome_jogo}\n"
                f"Mercado: {label}\n"
                f"Odd: {odd:.2f} (faixa 1,45 a 1,65)\n"
                f"Gestão sugerida: 1% da banca\n"
                f"Aviso: Jogue com responsabilidade (+18)."
            )
        elif pernas:
            dupla_candidatas.append((j, nome_jogo, pernas[0][0], pernas[0][1]))
        if len(sinais_msg) >= 2:
            break

    if not sinais_msg and len(dupla_candidatas) >= 2:
        (j1, n1, m1, o1), (j2, n2, m2, o2) = dupla_candidatas[0], dupla_candidatas[1]
        odd_total = o1 * o2
        if ODD_MIN <= odd_total <= ODD_MAX:
            sinais_json.append({
                "tipo": "Dupla",
                "liga": f"{j1['league']['name']} + {j2['league']['name']}",
                "jogo": f"{j1['teams']['home']['name']} x {j1['teams']['away']['name']} + {j2['teams']['home']['name']} x {j2['teams']['away']['name']}",
                "mercado": f"1) {m1} ({o1:.2f}) + 2) {m2} ({o2:.2f})",
                "odd": round(odd_total, 2),
                "gestao": "1% da banca",
            })
            sinais_msg.append(
                f"🟢 GreenSinalPro | PRÉ-JOGO (Dupla Combinada)\n"
                f"1) {n1} — {m1} ({o1:.2f})\n"
                f"2) {n2} — {m2} ({o2:.2f})\n"
                f"Odd total: {odd_total:.2f} (faixa 1,45 a 1,65)\n"
                f"Gestão sugerida: 1% da banca\n"
                f"Aviso: Jogue com responsabilidade (+18)."
            )

    salvar_json(hoje, jogos, sinais_json)

    if sinais_msg:
        for msg in sinais_msg[:3]:
            enviar_telegram(msg)
    elif not jogos:
        enviar_telegram(f"GreenSinalPro ({hoje})\nSem jogos das 10 principais ligas hoje. Gestão: 1% da banca | +18.")
    else:
        linhas = [f"📊 GreenSinalPro | Robô na nuvem ativo ({hoje})"]
        linhas.append(f"Encontrados {len(jogos)} jogos nas 10 principais ligas hoje:")
        for j in jogos[:5]:
            linhas.append(f"• {j['league']['name']}: {j['teams']['home']['name']} x {j['teams']['away']['name']}")
        linhas.append("\nNenhuma odd dentro de 1,45–1,65 na amostra checada agora.")
        linhas.append("Gestão: 1% da banca | Jogue com responsabilidade (+18).")
        enviar_telegram("\n".join(linhas))


if __name__ == "__main__":
    main()
