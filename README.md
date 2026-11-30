# housing-alert

서울시 청년안심주택 모집공고 게시판을 하루 세 번 확인해서, 관심 지역 공고와 공공임대 정기 모집 공고가 새로 올라오면 [ntfy](https://ntfy.sh) 로 폰에 알리는 작은 프로그램입니다.

- 프로그램: `check.py` (파이썬, 공고문 PDF 읽기에만 pypdf 사용)
- 실행: GitHub Actions `.github/workflows/check.yml`
- 설정(비밀값): `NTFY_TOPIC`, `KEYWORDS`, `AREA_WORDS`, `AREA_LABEL`
- 이미 본 공고 번호: `seen.json`
