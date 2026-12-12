# 나만의 용돈 기입장

Python 3.10 이상에서 실행하는 콘솔 가계부입니다. 표준 라이브러리만 사용하며 별도 설치가 필요 없습니다.

## 첫 거래 기록하기

저장소 최상위 폴더에서 실행합니다.

```console
$ python -m budget_app add
날짜(YYYY-MM-DD): 2024-01-15
타입(income/expense): expense
카테고리(food, transport, rent, salary, etc): food
금액(양수): 15000
메모(선택): 점심
태그(쉼표로 구분, 선택): meal,외식
[저장 완료] id=TX-b89a5d1a68c0412297f78a023c3628b3
```

날짜는 실제 달력에 있는 날만 허용합니다. 금액은 쉼표 없이 원 단위 양의 정수로 입력합니다. 메모와 태그는 엔터로 건너뛸 수 있습니다.

```sh
python -m budget_app list --limit 5
python -m budget_app budget set --month 2024-01 --amount 10000
python -m budget_app summary --month 2024-01 --top 3
```

위 거래만 있다면 다음 결과가 나옵니다.

```text
총 수입 0원
총 지출 15,000원
잔액 -15,000원
예산 10,000원 (사용률 150.0%)
[경고] 예산 초과 5,000원

지출 TOP 3
1) food 15,000원
```

모든 명령과 하위 명령에서 `--help`를 지원합니다. 성공하면 종료 코드 0을 반환합니다. 잘못된 입력이나 파일 오류는 표준 오류에 원인과 힌트를 출력하고 코드 1로 종료합니다.

```sh
python -m budget_app --help
python -m budget_app update --help
python -m budget_app budget set --help
```

## 명령 사용법

### 거래 조회와 검색

```sh
python -m budget_app list
python -m budget_app search --from 2024-01-01 --to 2024-01-31 --category food --type expense --q 점심 --tag meal
```

- 목록은 거래 날짜가 최신인 순서로 기본 10건을 표시합니다. 같은 날짜에는 새로 추가하거나 수정한 거래가 먼저 나옵니다.
- 검색은 모든 조건을 동시에 만족하는 거래를 출력합니다. 시작일과 종료일을 포함하며 한쪽만 지정할 수도 있습니다.
- `--q`는 메모에서 대소문자를 구분하지 않고 부분 일치로 찾습니다. `--tag`는 태그 하나와 정확히 일치해야 합니다.

### 수정과 삭제

수정은 **옵션 방식**입니다. 아래 예시의 ID를 실제 `list` 결과에 나온 값으로 바꿔 실행하세요.

```sh
python -m budget_app update --id TX-b89a5d1a68c0412297f78a023c3628b3 --amount 13000 --memo "점심 할인" --tags "meal,할인"
python -m budget_app delete --id TX-b89a5d1a68c0412297f78a023c3628b3
```

`--date`, `--type`, `--category`, `--amount`, `--memo`, `--tags` 중 하나 이상을 지정합니다. 생략한 필드는 유지하며 `--memo=` 또는 `--tags=`로 내용을 비웁니다. 없는 ID를 지정하면 변경 없이 종료합니다.

수정·삭제할 ID가 두 번 이상 발견되면 장부를 변경하지 않습니다. 손상된 JSON은 파일명과 행 번호를 확인한 뒤 백업에서 복원하세요. CP949 등으로 출력을 전달할 때 표시할 수 없는 문자는 이스케이프하며, 장부에는 원문을 저장합니다.

### 카테고리와 예산

```sh
python -m budget_app category list
python -m budget_app category add --name 도서
python -m budget_app category remove --name 도서
python -m budget_app budget set --month 2024-01 --amount 500000
python -m budget_app budget get --month 2024-01
python -m budget_app summary --month 2024-01 --top 5
```

- 카테고리 추가와 삭제에서 `--name`을 생략하면 이름을 물어봅니다. 거래나 반복 규칙에서 사용 중인 카테고리는 삭제할 수 없습니다.
- 같은 달의 예산을 다시 설정하면 이전 금액을 교체합니다. 사용률은 총지출을 예산으로 나눈 백분율이며 지출이 예산보다 클 때만 경고합니다.
- 요약은 기본적으로 지출 상위 3개 카테고리를 보여 줍니다. 거래가 없는 달에는 `데이터 없음`을 표시합니다.

### CSV 가져오기와 내보내기

```sh
python -m budget_app export --month 2024-01 --out january.csv
python -m budget_app export --from 2024-01-15 --to 2024-02-14 --out period.csv
python -m budget_app --data-dir ./practice import --from january.csv
```

내보내기에는 월 또는 시작일과 종료일이 필요합니다. 월과 날짜를 함께 주면 두 조건이 겹치는 범위만 저장합니다. 출력 경로는 `.csv`로 끝나야 하며, 성공하면 같은 이름의 기존 파일을 교체합니다.

UTF-8 인코딩과 헤더를 사용합니다. 가져올 때 UTF-8 BOM도 허용합니다. 긴 메모를 다시 읽을 수 있도록 가져오는 동안 CSV의 기본 필드 길이 제한을 늘립니다.

| 열 | 필수 | 형식 |
| --- | --- | --- |
| date | 예 | YYYY-MM-DD |
| type | 예 | income 또는 expense |
| category | 예 | 대상 장부에 등록된 이름 |
| amount | 예 | 양의 정수 |
| memo | 아니요 | 문자열 |
| tags | 아니요 | 쉼표로 구분한 태그 |

```csv
date,type,category,amount,memo,tags
2024-01-15,expense,food,15000,"점심, 커피","meal,외식"
2024-01-01,income,salary,3000000,월급,
```

선택 열은 헤더에서 생략할 수 있습니다. 헤더에 포함했다면 빈 값도 쉼표로 자리를 유지합니다. 한 행이라도 잘못되면 전체 가져오기를 취소합니다. **가져올 때마다 새 ID를 발급하므로 같은 CSV를 두 번 가져오면 거래도 두 번 등록됩니다.** 원래 ID와 설정을 함께 보존하려면 ZIP 백업을 사용하세요.

### 반복 거래

```sh
python -m budget_app repeat add
python -m budget_app repeat list
python -m budget_app repeat generate --month 2024-02
python -m budget_app repeat remove --id R-b89a5d1a68c0412297f78a023c3628b3
```

`repeat add`에서 매월 반복일(1~31)과 거래 내용을 입력합니다. `generate`를 실행하면 지정한 달에 각 규칙의 거래를 한 번씩 생성합니다. 해당 일이 없으면 말일을 사용합니다. 예를 들어 31일 규칙은 2024년 2월 29일에 적용됩니다.

규칙 ID와 월로 거래 ID를 정하므로 같은 달에 다시 실행해도 기존 거래를 건너뜁니다. 생성된 거래를 삭제하면 다시 생성할 수 있습니다. 규칙 삭제에는 `repeat list`에서 확인한 규칙 ID를 사용하며 이미 생성된 거래는 남습니다.

## 저장 위치와 백업

실행한 폴더 기준 `./data`에 UTF-8 JSONL 파일을 자동 생성합니다. 한 줄에 JSON 객체 하나를 저장합니다. `--data-dir`로 다른 장부를 선택할 수 있습니다.

| 파일 | 저장 내용 |
| --- | --- |
| transactions.jsonl | id, date, type, category, amount, memo, tags 배열 |
| categories.jsonl | name |
| budgets.jsonl | month, amount |
| rules.jsonl | id, day, type, category, amount, memo, tags 배열 |

카테고리 파일이 비어 있으면 시작할 때 `food`, `transport`, `rent`, `salary`, `etc`를 등록합니다. 같은 저장 폴더에서는 `.budget.lock`으로 동시 실행을 막습니다. 명령이 끝나면 잠금은 풀리며 빈 잠금 파일은 남습니다.

```sh
python -m budget_app backup
python -m budget_app --data-dir ./practice backup
```

각 저장 폴더에 네 파일을 담은 `backup-YYYYMMDD-HHMMSS-ffffff.zip`이 생성됩니다. 복원하려면 ZIP을 새 폴더에 풀고 `python -m budget_app --data-dir ./restored list`처럼 압축을 푼 폴더를 지정합니다.

## 구현과 검증

- [models.py](budget_app/models.py)는 데이터 클래스와 날짜, 금액, 타입 검증을 담당합니다.
- [storage.py](budget_app/storage.py)의 `JsonLines.__iter__`는 한 줄씩 읽어 `yield`합니다. 저장할 때 날짜 내림차순으로 병합하므로 목록은 요청 건수에서 읽기를 중단합니다. 추가·수정·삭제에는 파일 전체를 순차적으로 다시 쓰는 시간이 듭니다. 임시 파일 쓰기와 동기화가 끝난 뒤 `os.replace`로 교체합니다.
- [service.py](budget_app/service.py)의 `Ledger.search`는 `Iterator[Transaction]`을 반환합니다. 호출자는 거래를 한 건씩 처리할 수 있고 월별 요약은 수입과 카테고리별 합계만 유지합니다.
- [csv_io.py](budget_app/csv_io.py)는 CSV를 2,000행씩 정렬한 뒤 임시 파일들을 병합합니다. 큰 파일을 가져올 때 임시 파일과 교체할 거래 파일을 위한 디스크 여유 공간이 필요합니다.
- [cli.py](budget_app/cli.py)는 입력과 명령 실행을 담당합니다. `@handle_errors`가 공통 오류 안내와 종료 코드를 처리합니다. [formatting.py](budget_app/formatting.py)는 화면에 표시할 표와 월별 요약을 만듭니다.

테스트는 임시 폴더에서 실행되며 실제 장부에 접근하지 않습니다.

```sh
python -m unittest -v
```
