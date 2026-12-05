# entryCrawling

[gangnambside.com/feed](https://gangnambside.com/feed)에서 **오늘의 엔트리**(가게별 출근 명단)를 수집하는 크롤러입니다.

피드는 Next.js로 브라우저에서 렌더링되고 "더보기" 버튼으로 글을 더 불러오기 때문에,
Playwright(헤드리스 Chromium)로 페이지를 열어 버튼을 누른 뒤 BeautifulSoup으로 `<article>` 카드를 파싱합니다.

## 추출 규칙

1. 태그가 `엔트리`인 글 중 게시 시각(`14시간 전` 등)이 **20시간 이내**인 글만 오늘 엔트리로 봅니다.
   마지막 글이 20시간을 넘을 때까지 "더보기"를 자동으로 누릅니다.
2. 같은 가게 글이 여러 개면 가장 최신 글 하나만 씁니다.
3. 명단에서 헤더(가게명·인원수, 날짜, `총 N명`)는 건너뛰고, 괄호 `( )` 안 이름도 명단에 넣습니다.
4. 이름에 붙은 영문과 숫자는 뗍니다: `N민지` → `민지`, `n나라2` → `나라`, `조은2` → `조은`, `(소율2)` → `소율`.
   이름은 두 글자까지만 씁니다(셋째 글자는 한글로 적은 번호로 봄): `지연투` → `지연`, `재희삼` → `재희`.
   떼고 나서 같은 이름이 한 글에 두 번 나오면 한 번만 넣습니다.
5. 가게 이름(피드의 `@가게명`)을 DB `INFO_STORE` 테이블 기준으로 storeNo로 바꿉니다.
   목록에 없는 가게는 경고를 출력하고 건너뜁니다.

### 가게 목록 (INFO_STORE)

가게 매핑은 코드에 적혀 있지 않고 `chatBot_DB.INFO_STORE`에서 읽습니다.

| 컬럼 | 용도 |
|---|---|
| `storeNo` | 저장할 가게 번호 |
| `storeName` | 현재 이름. 피드의 `@가게명`과 맞춰 볼 기본 이름 (우선) |
| `storeOldName` | 이전 이름(보조). 여러 개면 쉼표로 구분: `다소다,줄리아나` |

- `entry_crawler.py`는 실행할 때마다, `entry_watcher.py`는 **확인 주기마다** 이 테이블을 다시 읽습니다.
  DB에서 가게를 추가·수정하면 코드 수정이나 재시작 없이 다음 확인부터 반영됩니다.
- 매핑이 없어 건너뛴 글은 처리 기록에 남기지 않으므로, 나중에 DB에 가게를 추가하면 (20시간 이내 글이라면) 그때 저장됩니다.
- `storeName`이 우선입니다. 이전 이름이 다른 가게의 현재 이름과 같으면 현재 이름 쪽 가게로 봅니다
  (예: `갤러리`는 86의 현재 이름이므로 138의 이전 이름 `갤러리`는 무시).
- 이전 이름끼리 여러 가게에 겹치면(예: `아우라`) 그 이름만 쓰지 않습니다. 각 가게의 현재 이름은 그대로 씁니다.
- 감시 중 `INFO_STORE` 읽기에 실패하면 직전에 읽은 목록으로 계속합니다.

## 출력

```json
[
  {"storeNo": 106, "workerName": "우영"},
  {"storeNo": 106, "workerName": "다빈"}
]
```

## 설치 및 사용법

```bash
pip install -r requirements.txt
playwright install chromium

python entry_crawler.py                        # JSON을 stdout으로 출력
python entry_crawler.py -o entries.json
python entry_crawler.py --format csv -o entries.csv
python entry_crawler.py --max-hours 24         # 기준 시간 변경
python entry_crawler.py --html saved.html      # 저장해 둔 HTML 파일 파싱
```

가게 목록을 DB에서 읽기 때문에 `entry_crawler.py`도 아래 `.env` 설정이 필요합니다.

## 새 엔트리 자동 저장 (MySQL)

`entry_watcher.py`는 피드를 계속 확인하다가 **새 엔트리 글이 올라오면** 그 글의 명단을
`ENTRY_TODAY`, `ENTRY_ALLDAY` 테이블에 넣습니다.

```sql
INSERT INTO ENTRY_TODAY (storeNo, workerName) VALUES (?, ?)
ON DUPLICATE KEY UPDATE insertCount = insertCount + 1;

INSERT INTO ENTRY_ALLDAY (storeNo, workerName, lastAttendanceAt) VALUES (?, ?, CURRENT_TIMESTAMP)
ON DUPLICATE KEY UPDATE lastAttendanceAt = CURRENT_TIMESTAMP;
```

- 20시간 이내 `엔트리` 글 중 처음 보는 글만 넣습니다. 같은 가게가 글을 다시 올리면 그 글도 새 글로 넣습니다.
- 처리한 글은 `seen_posts.json`에 기록해서, 프로그램을 껐다 켜도 같은 글을 다시 넣지 않습니다
  (피드에 글 ID가 없어 가게 + 본문 내용으로 같은 글인지 판단합니다).
- 네트워크나 DB 오류가 나면 로그만 남기고 다음 주기에 다시 시도합니다.
- Ctrl+C·창 닫기 등 종료 신호를 받으면 진행 중인 확인을 마치고(브라우저·DB 연결 정리) 종료합니다.
  한 번 더 누르면 즉시 강제 종료합니다.
- `ENTRY_TODAY` 초기화는 DB에서 하루 한 번 처리하는 것을 전제로 합니다.

### 설정

프로젝트 폴더에 `.env` 파일을 만들고 접속 정보를 적습니다. `.env`는 `.gitignore`에 들어 있어 커밋되지 않습니다.

```
CHATBOT_MYSQL_HOST=...
CHATBOT_MYSQL_PORT=3306
CHATBOT_MYSQL_USER=...
CHATBOT_MYSQL_PASSWORD=...
CHATBOT_MYSQL_DATABASE=chatBot_DB
```

### 실행

```bash
python entry_watcher.py                   # 60초마다 확인, Ctrl+C 로 종료
python entry_watcher.py --interval 300    # 5분마다 확인
python entry_watcher.py --once            # 한 번만 확인 (작업 스케줄러에 등록할 때)
python entry_watcher.py --skip-existing   # 시작 시점에 이미 있는 글은 넣지 않고 그 이후 글만
```

## 테스트

```bash
python -m unittest -v
```
