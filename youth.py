"""온통청년 청년정책 목록에서 새로 올라온, 나에게 맞을 만한 정책을 주 1회 모아 폰으로 알린다.

- 데이터: 온통청년 오픈API https://www.youthcenter.go.kr/go/ythip/getPlcy (인증키 필요)
- 거르기: 지역(법정 시군구 코드), 나이, 아직 신청할 수 있는지, 특정 대상 전용 정책 빼기
- 폰 알림: ntfy
- 이미 본 정책 번호는 youth_seen.json 에 남긴다

환경 변수
  YOUTH_API_KEY  온통청년 오픈API 인증키
  NTFY_TOPIC     ntfy 주제 이름 (비우면 보내지 않고 화면에만 찍는다)
  ZIP_CODE       내 시군구 코드 5자리 (전국·시도 정책도 이 코드를 포함하므로 이것 하나로 거른다)
  BIRTH_YEAR     태어난 해 (만 나이를 1년 폭으로 어림한다)
  STATE_FILE     기록 파일 (기본 youth_seen.json)
  DUMP=1         첫 정책 2건의 원본을 찍고 끝낸다 (필드 확인용)
"""

import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

API = "https://www.youthcenter.go.kr/go/ythip/getPlcy"
DETAIL = "https://www.youthcenter.go.kr/youthPolicy/ythPlcyTotalSearch/ythPlcyDetail/{}"
KST = dt.timezone(dt.timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (housing-alert)"}
PAGE_SIZE = 100
MAX_ITEMS = 10  # 알림 한 번에 보여 줄 정책 수

# 특정 대상 전용 정책은 뺀다 (정책 이름·참여 대상 글에 들어 있으면)
EXCLUDE = [
    "장애", "자립준비", "보호종료", "제대군인", "보훈", "국가유공", "신혼", "예비부부", "결혼",
    "출산", "임신", "난임", "육아", "자녀", "한부모", "다문화", "북한이탈", "탈북", "농업", "농촌",
    "영농", "어업", "어촌", "귀농", "귀어", "귀촌", "임업", "외국인", "장병", "군인", "중장년",
    "노인", "어르신", "경력단절", "고등학생", "청소년", "미성년",
]


def get(d, *names):
    for n in names:
        v = d.get(n)
        if v not in (None, ""):
            return v
    return ""


def fetch_all(key):
    items, page = [], 1
    while True:
        q = urllib.parse.urlencode(
            {"apiKeyNm": key, "pageNum": page, "pageSize": PAGE_SIZE, "rtnType": "json"})
        req = urllib.request.Request(f"{API}?{q}", headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode("utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise RuntimeError("온통청년 응답이 JSON 이 아님 (인증키 확인 필요): " + raw[:120])
        res = data.get("result") or {}
        rows = res.get("youthPolicyList") or []
        total = int(((res.get("pagging") or res.get("paging") or {}).get("totCount")) or 0)
        if os.environ.get("DUMP"):
            print("totCount", total)
            print(json.dumps(rows[:2], ensure_ascii=False, indent=1))
            sys.exit(0)
        items += rows
        if not rows or len(items) >= total:
            return items
        page += 1
        time.sleep(1.2)  # 연속 호출하면 막힌다는 기록이 있음


def ymd(s):
    s = re.sub(r"\D", "", str(s or ""))
    if len(s) >= 8:
        try:
            return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            return None
    return None


def apply_end(p):
    """신청 마감일. 상시·미정이면 None."""
    m = re.findall(r"\d{8}", str(get(p, "aplyYmd")))
    if len(m) >= 2:
        return ymd(m[-1])
    return ymd(get(p, "bizPrdEndYmd"))


# 받는 지원이 아니라 기관이 하는 일(홍보·제도 개선 등)인 정책은 뺀다
ADMIN = ["홍보", "모니터링", "고도화", "활성화", "제도 개선", "제도개선", "청렴"]
SKIP_CATEGORY = ["참여･기반", "참여·기반"]


def region_ok(p, zip_code):
    """내 시군구가 들어 있고, (내 시도 안 정책이거나) 중앙정부·공공기관 정책이면 통과.
    다른 지자체가 '전국 누구나'로 등록한 정책(예: 다른 도로 이주하는 청년 지원)은 뺀다."""
    zips = [z for z in str(get(p, "zipCd")).split(",") if z.strip()]
    if not zip_code or not zips:
        return True
    if zip_code not in zips:
        return False
    if all(z[:2] == zip_code[:2] for z in zips):
        return True
    inst = str(get(p, "rgtrHghrkInstCd", "rgtrUpInstCd", "rgtrInstCd", "sprvsnInstCd")).strip()
    return inst[:1] in ("1", "B")


def matches(p, zip_code, age_lo, age_hi, today):
    if not region_ok(p, zip_code):
        return False
    if any(c in str(get(p, "lclsfNm")) for c in SKIP_CATEGORY):
        return False
    if any(w in str(get(p, "plcyNm")) for w in ADMIN):
        return False
    try:
        lo = int(get(p, "sprtTrgtMinAge") or 0)
        hi = int(get(p, "sprtTrgtMaxAge") or 0)
    except ValueError:
        lo = hi = 0
    if lo and lo > age_hi:
        return False
    if hi and hi < age_lo:
        return False
    if get(p, "aplyPrdSeCd") == "0057003":  # 신청 기간 구분: 마감
        return False
    end = apply_end(p)
    if end and end < today:
        return False
    text = " ".join(str(get(p, k)) for k in ("plcyNm", "ptcpPrpTrgtCn", "addAplyQlfcCndCn"))
    if any(w in text for w in EXCLUDE):
        return False
    return True


def line(p):
    end = apply_end(p)
    due = f"마감 {end:%m/%d}" if end else ("상시" if get(p, "aplyPrdSeCd") == "0057002" else "기간 미정")
    cat = get(p, "mclsfNm", "lclsfNm")
    return f"· {get(p, 'plcyNm')} ({due}{', ' + cat if cat else ''})\n  {DETAIL.format(get(p, 'plcyNo'))}"


def send(topic, title, message, priority=3):
    print(f"--- 알림 (우선순위 {priority}) ---\n{title}\n{message}\n")
    if not topic:
        return
    body = {"topic": topic, "title": title, "message": message, "priority": priority,
            "tags": ["bell"], "click": "https://www.youthcenter.go.kr"}
    req = urllib.request.Request("https://ntfy.sh/", headers={"Content-Type": "application/json", **UA},
                                 data=json.dumps(body, ensure_ascii=False).encode())
    urllib.request.urlopen(req, timeout=30).read()


def main():
    key = os.environ.get("YOUTH_API_KEY", "").strip()
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    zip_code = os.environ.get("ZIP_CODE", "").strip()
    birth = int(os.environ.get("BIRTH_YEAR") or 0)
    state_file = os.environ.get("STATE_FILE", "youth_seen.json")
    today = dt.datetime.now(KST).date()
    age_hi = today.year - birth if birth else 99
    age_lo = age_hi - 1 if birth else 0

    try:
        state = json.load(open(state_file, encoding="utf-8"))
    except FileNotFoundError:
        state = {}
    seen = state.get("seen", {})
    if isinstance(seen, list):  # 예전 형식
        seen = {n: "" for n in seen}
    first_run = not seen

    def sig(p):
        return f'{get(p, "aplyPrdSeCd")}|{get(p, "aplyYmd")}'


    try:
        items = fetch_all(key)
    except Exception as e:
        print("목록 받기 실패:", e)
        send(topic, "청년정책 알림: 확인 실패", f"{e}\n계속되면 클로드에게 말해 주세요.")
        return 0

    fit = [p for p in items if matches(p, zip_code, age_lo, age_hi, today)]
    # 처음 보는 정책 + 신청 기간이 바뀌어 다시 열린 정책
    new_fit = [p for p in fit if seen.get(str(get(p, "plcyNo"))) != sig(p)]
    far = dt.date(9999, 1, 1)
    new_fit.sort(key=lambda p: apply_end(p) or far)

    if first_run:
        fit.sort(key=lambda p: apply_end(p) or far)
        msg = (f"매주 월요일 아침, 새로 올라온 청년정책 중 맞을 만한 것을 모아 보내 드립니다.\n"
               f"지금 신청할 수 있는 정책 {len(fit)}건 (전체 {len(items)}건 중). 마감 가까운 순:\n"
               + "\n".join(line(p) for p in fit[:MAX_ITEMS]))
        send(topic, "청년정책 주간 알림을 켰습니다", msg)
    elif new_fit:
        msg = "\n".join(line(p) for p in new_fit[:MAX_ITEMS])
        if len(new_fit) > MAX_ITEMS:
            msg += f"\n외 {len(new_fit) - MAX_ITEMS}건 (온통청년에서 확인)"
        send(topic, f"이번 주 새 청년정책 {len(new_fit)}건", msg)
    else:
        send(topic, "이번 주 새 청년정책 없음", f"{len(items)}건 확인, 새로 맞는 정책은 없습니다.", priority=1)

    seen.update({str(get(p, "plcyNo")): sig(p) for p in items})
    state["seen"] = dict(sorted(seen.items()))
    json.dump(state, open(state_file, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(f"전체 {len(items)}건, 맞는 것 {len(fit)}건, 새로 맞는 것 {len(new_fit)}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
