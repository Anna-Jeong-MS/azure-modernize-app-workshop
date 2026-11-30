# 7. Auto Scale 구성 및 부하 테스트

> ⏱ 20분 | HTTP 동시 요청 기반 **자동 크기 조정(KEDA)** 을 설정하고, **Azure Load Testing**으로 AGW에 부하를 줘서 복제본이 1개에서 10개로 늘어나는 것을 확인합니다.

| 만드는 것 | 이름 | AWS 비교 |
| --- | --- | --- |
| HTTP 크기 조정 규칙 | `http-scaler` | ECS Service Auto Scaling (Target Tracking) |
| Azure Load Testing | `lt-hfn-userXX` | Distributed Load Testing on AWS |

## 7-0. PostgreSQL 최대 연결 수 늘리기 (사전 작업)

> ⚠️ **리허설 이슈 – 503 대량 발생**: 처음 부하 테스트에서 복제본은 10개로 늘었지만 요청의 약 70%가 **503**이었습니다. 앱 로그에는 아래 오류가 반복됐습니다.
>
> `FATAL: remaining connection slots are reserved for roles with the SUPERUSER attribute`
>
> **원인**: Burstable `Standard_B2ats_v2`의 기본 `max_connections`는 **25**이고, 그중 15개(`superuser_reserved_connections` 10 + `reserved_connections` 5)가 예약되어 앱이 쓸 수 있는 연결은 **10개**뿐입니다. 반면 복제본 10개 × 복제본당 연결 풀이 이 한도를 훨씬 넘었습니다.
>
> 🗣️ **핵심 메시지**: 앱을 수평 확장하면 **DB 연결 수도 함께 늘어납니다.** `최대 복제본 수 × 복제본당 풀 크기 ≤ DB 사용 가능 연결 수`를 맞춰야 합니다. 운영에서는 PgBouncer(Flexible Server 내장)를 켜거나 DB SKU를 키웁니다.

부하 테스트 전에 `max_connections`를 50으로 늘립니다(사용 가능 연결 35개 ≥ 복제본 10개 × 풀 3개).

1. `pg-hfn-userXX-xxxxx` → `설정` > `서버 매개 변수` → `max_connections` 검색 → 값 `50` → `저장`
2. 정적 매개 변수라서 **서버 다시 시작**이 필요합니다(약 1분).

```bash
source ~/hfn-lab.env
az postgres flexible-server parameter set -g $RG -s $PG -n max_connections --value 50
az postgres flexible-server restart -g $RG -n $PG
```

> ℹ️ 데모 앱은 연결 풀 최대 크기를 환경 변수 `PG_POOL_MAX_SIZE`(기본값 `3`)로 조정합니다. 리허설에서는 처음에 풀 크기가 10으로 고정되어 있어서 코드를 수정한 이미지 `1.1`로 다시 배포했습니다. 이 리포지토리의 `app/`은 수정된 코드이므로 모듈 3에서 빌드한 이미지를 그대로 쓰면 됩니다.

## 7-1. HTTP 크기 조정 규칙 구성

1. `ca-signage-hub` → `앱` > **`스케일링`** 으로 이동합니다.
2. 아래와 같이 설정합니다.
   - 최소 복제본 수 **1** / 최대 복제본 수 **10**
   - 휴지 기간 `300`초 / 폴링 간격 `30`초 (기본값)
   - 규칙: 마법사가 만든 **`http-scaler`**(HTTP 크기 조정)를 그대로 사용합니다.
3. **`새 수정 버전으로 저장`** 을 클릭합니다.

   ![스케일링](images/07-01-aca-scale.png)

4. `http-scaler`를 클릭하면 **동시 요청 `10`** 을 확인할 수 있습니다(복제본 1개가 동시 요청 10개를 넘으면 확장).

   ![HTTP 크기 조정 규칙](images/07-02-aca-scale-rule-http.png)

> 🗣️ **설명**
> - Container Apps는 **KEDA** 기반으로 확장합니다. HTTP 규칙은 복제본 한 개당 동시 요청 수를 기준으로 복제본 수를 정합니다(예: 동시 50 → 약 5개).
> - 최소 0으로 두면 유휴 비용이 없지만 Cold Start가 생깁니다. 사이니지 단말처럼 요청이 계속 들어오는 서비스는 **최소 1 이상**을 권장합니다.
> - 부하가 끝나면 **휴지 기간(300초)** 이 지난 뒤 Scale-in이 시작됩니다.

## 7-2. Azure Load Testing 리소스 생성 (모듈 6 대기 시간에 미리 진행 가능)

1. 상단 검색창에서 `Azure Load Testing` → **Azure App Testing** 화면에서 `Azure Load Testing` → `만들기`

   ![Azure App Testing](images/07-03-app-testing-hub.png)

2. `기본` 탭
   - 리소스 그룹 `rg-hfn-lab-userXX`, 이름 `lt-hfn-userXX`
   - 지역: **`Japan East`**
3. `검토 + 만들기` → `만들기`

   ![Load Testing 만들기](images/07-04-alt-create.png)

> ⚠️ **리허설 결과**: Azure Load Testing은 **Korea Central을 지원하지 않습니다**(지역 목록에 없음). 가까운 `Japan East`를 사용합니다. 부하 엔진은 인터넷에서 AGW 공인 IP로 요청을 보내므로 지역이 달라도 문제없습니다.
>
> ℹ️ Azure Load Testing은 이제 **Azure App Testing**에 포함되어 있습니다(리소스와 사용법은 동일).

## 7-3. URL 기반 부하 테스트 실행

1. `lt-hfn-userXX` → `개요` → **HTTP 요청을 추가하여 만들기** → `만들기`

   ![Load Testing 개요](images/07-05-alt-overview.png)

2. `기본` 탭
   - 테스트 이름 `signage-playlist-load`
   - 고급 설정 사용: **해제**
   - 테스트 URL: `http://<AGW 공인 IP>/api/playlist?screen=SCR-0001`
   - 로드 지정 `가상 사용자` / 가상 사용자 수 **50** / 테스트 기간 **3**분 / 램프업 **1**분

   ![URL 테스트](images/07-06-alt-url-test.png)

3. `검토 + 만들기` → `만들기` (`만든 후 테스트 실행`이 기본으로 켜져 있어 바로 실행됩니다)

> 💡 `/api/playlist`는 사이니지 단말이 주기적으로 호출하는 API입니다. 앱이 요청마다 `SIMULATED_LATENCY_MS`(100ms)만큼 대기하므로 동시 요청이 쉽게 쌓여 확장을 관찰하기 좋습니다.

## 7-4. Scale-out 관찰

테스트가 실행되는 동안 아래를 함께 봅니다.

1. **`앱` > `수정 버전 및 복제본` → `복제본` 탭**: 복제본이 1개 → **10개**로 늘어납니다.

   ![복제본 10개](images/07-07-aca-revisions-replicas.png)

2. **브라우저 `http://<AGW 공인 IP>/` 새로고침**: 하단 `Served by` 값이 바뀝니다(여러 복제본으로 분산).
3. **Cloud Shell**에서 복제본 수 추이를 봅니다.

```bash
source ~/hfn-lab.env
for i in $(seq 1 15); do
  echo "$(date +%T) replicas=$(az containerapp replica list -g $RG -n $APP --query 'length(@)' -o tsv)"
  sleep 20
done
```

리허설 결과:

```text
10:24:25 replicas=1
10:24:53 replicas=1
10:25:18 replicas=9
10:25:45 replicas=10
...
```

4. **Load Testing 결과**: 테스트가 끝나면 결과 화면에서 통계를 확인합니다.

   ![Load Testing 결과](images/07-08-alt-result.png)

| 항목 | 리허설 결과 (7-0 적용 후) |
| --- | --- |
| 총 요청 | 52,458 |
| 오류 비율 | **0%** |
| P90 응답 시간 | 148 ms |
| 처리량 | 291 req/s |
| 복제본 | 1 → 10 (약 1분 이내) |

5. 테스트가 끝나고 약 5분 뒤 복제본이 **1개로 줄어드는 것**(Scale-in)을 확인합니다(모듈 8을 진행하면서 확인).

<details>
<summary>⌨️ CLI 따라잡기 / Load Testing 대체 방법</summary>

```bash
source ~/hfn-lab.env
az containerapp update -g $RG -n $APP \
  --min-replicas 1 --max-replicas 10 \
  --scale-rule-name http-scaler --scale-rule-type http --scale-rule-http-concurrency 10

az load create -g $RG -n lt-hfn-$USER_ID -l japaneast

# (대체) Cloud Shell에서 동시 50개 요청 × 6000건
seq 1 6000 | xargs -P 50 -I{} curl -s -o /dev/null -w "%{http_code}\n" \
  "http://$AGW_IP/api/playlist?screen=SCR-0001" | sort | uniq -c
```

</details>

## 🛠️ 트러블슈팅

| 증상 | 원인 | 해결 |
| --- | --- | --- |
| 부하 중 503이 대량 발생, 로그 `remaining connection slots are reserved...` | DB 사용 가능 연결(10개) < 복제본 × 풀 크기 | 7-0 (`max_connections` 50 + 재시작), `PG_POOL_MAX_SIZE` 조정 |
| 부하 중 503, 로그 `couldn't get a connection after 5.00 sec` | 위와 같은 원인으로 풀에서 연결을 못 받음 | 위와 동일 |
| 복제본이 늘지 않음 | 최소/최대 복제본이 1/1이거나 규칙이 없음 | `스케일링` 화면에서 최대 10, `http-scaler` 확인 |
| Load Testing 지역에 Korea Central 없음 | 서비스 미지원 지역 | `Japan East` 사용 |

---

⬅️ 이전: [6. Application Gateway WAF v2 구성](../6.%20Application%20Gateway%20WAF%20v2%20구성/README.md) | ➡️ 다음: [8. WAF 보안 테스트 및 로그 분석](../8.%20WAF%20보안%20테스트%20및%20로그%20분석/README.md)
