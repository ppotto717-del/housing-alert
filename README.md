# housing-alert

서울시 청년안심주택 모집공고 게시판을 하루 세 번 확인해서, 관심 지역 공고와 공공임대 정기 모집 공고가 새로 올라오면 [ntfy](https://ntfy.sh) 로 폰에 알리는 작은 프로그램입니다.

- 프로그램: `check.py` (파이썬, 공고문 PDF 읽기에만 pypdf 사용)
- 실행: GitHub Actions `.github/workflows/check.yml`
- 설정(비밀값): `NTFY_TOPIC`, `KEYWORDS`, `AREA_WORDS`, `AREA_LABEL`
- 이미 본 공고 번호: `seen.json`

## 청년정책 주간 알림

온통청년 오픈API 로 청년정책 전체를 받아, 지역·나이·신청 가능 여부로 거른 뒤 새로 올라왔거나 다시 열린 정책을 매주 월요일 아침에 모아 보냅니다.

- 프로그램: `youth.py`, 실행: `.github/workflows/youth.yml`
- 설정(비밀값): `YOUTH_API_KEY`, `ZIP_CODE`, `BIRTH_YEAR`, `NTFY_TOPIC`
- 이미 본 정책: `youth_seen.json` (정책 번호별 신청 기간)
