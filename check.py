"""서울시 청년안심주택 모집공고를 확인해서, 새 공고가 조건에 맞으면 폰으로 알린다.

- 공고 목록: soco.seoul.go.kr 청년안심주택 모집공고 게시판 (bbsListJson.json)
- 알리는 것: 제목에 관심 지역 단어가 들어간 공고 + [공공임대] 공고 전부
- 공공임대 공고는 공고문 PDF 를 열어 관심 지역 단지가 들어 있는지 찾아 본다
- 폰 알림: ntfy (https://ntfy.sh) 앱
- 이미 본 공고 번호는 seen.json 에 남긴다

환경 변수
  NTFY_TOPIC   알림 받을 ntfy 주제 이름 (비우면 보내지 않고 화면에만 찍는다)
  KEYWORDS     관심 지역 단어, 쉼표로 구분 (예: 강남,역삼)
  AREA_WORDS   공공임대 공고문 PDF 에서 찾을 단어, 쉼표로 구분 (예: 강남구,서초구)
  AREA_LABEL   알림 문구에 쓸 지역 이름 (기본 "관심 지역")
  STATE_FILE   기록 파일 경로 (기본 seen.json)
"""

import datetime as dt
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request

LIST_URL = "https://soco.seoul.go.kr/youth/pgm/home/yohome/bbsListJson.json"
VIEW_URL = "https://soco.seoul.go.kr/youth/bbs/BMSR00015/view.do?boardId={}&menuNo=400008"
FILE_URL = "https://soco.seoul.go.kr/coHouse/cmmn/file/fileDown.do?atchFileId={}&fileSn={}"
PAGES = 3  # 한 쪽에 10건, 3쪽이면 대략 3~4주 치
KST = dt.timezone(dt.timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (housing-alert)"}


def split_env(name, default=""):
    return [w.strip() for w in (os.environ.get(name) or default).split(",") if w.strip()]


def fetch_page(n):
    data = urllib.parse.urlencode({"bbsId": "BMSR00015", "pageIndex": n}).encode()
    req = urllib.request.Request(LIST_URL, data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["resultList"]


def fetch_notices():
    rows = []
    for n in range(1, PAGES + 1):
        rows += fetch_page(n)
    if not rows:
        raise RuntimeError("공고 목록이 비어 있음 (사이트 구조가 바뀌었을 수 있음)")
    return rows


def pdf_area_hits(atch_id, words):
    """공공임대 공고문 PDF 에서 관심 지역 단지 이름을 찾는다. 못 읽으면 None."""
    if not atch_id or not words:
        return None
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    for sn in (1, 2, 3):
        try:
            req = urllib.request.Request(FILE_URL.format(atch_id, sn), headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                blob = r.read()
            if not blob.startswith(b"%PDF"):
                continue
            text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(blob)).pages)
        except Exception:
            continue
        hits = []
        lines = text.splitlines()
        for i, line in enumerate(lines):
            # 공급현황 표는 "단지 이름" 다음 줄에 "(○○구 ○○동 123)" 식으로 주소가 온다
            if line.strip().startswith("(") and any(w in line for w in words):
                name = lines[i - 1].strip() if i > 0 else ""
                label = f"{name} {line.strip()}".strip()
                if label not in hits:
                    hits.append(label)
        return hits
    return None


def send(topic, title, message, url=None, priority=3, tags=None):
    print(f"--- 알림 (우선순위 {priority}) ---\n{title}\n{message}\n{url or ''}\n")
    if not topic:
        return
    body = {"topic": topic, "title": title, "message": message, "priority": priority}
    if url:
        body["click"] = url
    if tags:
        body["tags"] = tags
    req = urllib.request.Request(
        "https://ntfy.sh/",
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", **UA},
    )
    urllib.request.urlopen(req, timeout=30).read()


def describe(row):
    t = row["nttSj"]
    lines = [f"게시 {row.get('optn1') or '?'} · 청약 신청 {row.get('optn4') or '?'}"]
    return t, lines


def main():
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    keywords = split_env("KEYWORDS")
    area_words = split_env("AREA_WORDS")
    label = os.environ.get("AREA_LABEL") or "관심 지역"
    state_file = os.environ.get("STATE_FILE", "seen.json")
    now = dt.datetime.now(KST)
    today = now.date().isoformat()

    try:
        state = json.load(open(state_file, encoding="utf-8"))
    except FileNotFoundError:
        state = {}
    seen = set(state.get("seen", []))
    first_run = not seen

    try:
        rows = fetch_notices()
    except Exception as e:  # 사이트가 안 열리거나 구조가 바뀜 → 하루 한 번만 알린다
        print("목록 받기 실패:", e)
        if state.get("last_error") != today:
            send(topic, "청년주택 알림: 공고 확인 실패",
                 f"{e}\n하루 한 번만 알립니다. 계속되면 클로드에게 말해 주세요.", priority=3)
            state["last_error"] = today
            json.dump(state, open(state_file, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return 0  # 폰으로 이미 알렸으니 GitHub 실패 메일은 보내지 않는다

    def is_interest(row):
        t = row["nttSj"]
        return t.startswith("[공공임대]") or any(k in t for k in keywords)

    new_rows = [r for r in rows if str(r["boardId"]) not in seen]
    sent = 0

    if first_run:
        open_now = [r for r in rows if is_interest(r) and (r.get("optn4") or "") >= today]
        msg = f"{label} 청년안심주택 공고와 공공임대 정기 모집이 올라오면 알려 드립니다."
        if open_now:
            msg += "\n지금 신청 가능한 공고:\n" + "\n".join(
                f"· {r['nttSj']} (청약 {r.get('optn4')})" for r in open_now)
        else:
            msg += f"\n지금 신청 가능한 {label} 공고는 없습니다."
        send(topic, "청년주택 알림을 켰습니다", msg, priority=3, tags=["house"])
    else:
        for r in sorted(new_rows, key=lambda r: r["boardId"]):
            if not is_interest(r):
                continue
            title, lines = describe(r)
            pri = 4
            if title.startswith("[공공임대]"):
                hits = pdf_area_hits(r.get("atchFileId"), area_words)
                if hits:
                    names = list(dict.fromkeys(h.split(" (")[0] for h in hits))
                    lines.append(f"{label} 단지 포함: " + ", ".join(names))
                    pri = 5
                elif hits == []:
                    lines.append(f"공고문에서 {label} 단지를 못 찾음 (직접 확인 권장)")
                else:
                    lines.append("공고문을 열지 못함 — 직접 확인해 주세요")
            send(topic, title, "\n".join(lines), url=VIEW_URL.format(r["boardId"]), priority=pri,
                 tags=["house"])
            sent += 1

    seen |= {str(r["boardId"]) for r in rows}
    state["seen"] = sorted(seen, key=int)[-500:]
    state.pop("last_error", None)

    # 월요일 아침 첫 실행 때 소리 없는 '정상 작동' 기록 (앱 목록에만 남음)
    week = now.strftime("%G-W%V")
    if not first_run and now.weekday() == 0 and state.get("last_heartbeat") != week:
        send(topic, "청년주택 알림 정상 작동",
             f"{now:%m/%d} 기준 확인 정상. 최근 공고 {len(rows)}건 확인함.", priority=1)
        state["last_heartbeat"] = week

    json.dump(state, open(state_file, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"확인 {len(rows)}건, 새 공고 {len(new_rows)}건, 알림 {sent}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
