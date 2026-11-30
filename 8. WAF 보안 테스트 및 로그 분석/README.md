# 8. WAF 보안 테스트 및 로그 분석

> ⏱ 15분 | AGW WAF에 대표적인 공격(SQL Injection, XSS, Path Traversal, 악성 봇)을 보내 **403으로 차단**되는 것을 확인하고, **Log Analytics(KQL)** 로 WAF 로그와 Auto Scale 이벤트를 분석합니다.

## 8-1. 공격 시나리오 테스트 (Cloud Shell)

```bash
source ~/hfn-lab.env

# ① 정상 요청 → 200
curl -s -o /dev/null -w "정상      : %{http_code}\n" "http://$AGW_IP/api/campaigns?search=winter"

# ② SQL Injection → 403
curl -s -o /dev/null -w "SQLi      : %{http_code}\n" "http://$AGW_IP/api/campaigns?search=1%27%20OR%20%271%27%3D%271"

# ③ XSS → 403
curl -s -o /dev/null -w "XSS       : %{http_code}\n" "http://$AGW_IP/api/campaigns?search=%3Cscript%3Ealert(1)%3C%2Fscript%3E"

# ④ Path Traversal(LFI) → 403
curl -s -o /dev/null -w "LFI       : %{http_code}\n" "http://$AGW_IP/api/campaigns?file=..%2F..%2F..%2Fetc%2Fpasswd"

# ⑤ 사용자 지정 규칙: 악성 봇 User-Agent → 403
curl -s -o /dev/null -w "BadBot UA : %{http_code}\n" -A "BadBot/1.0" "http://$AGW_IP/"
```

리허설 결과:

```text
정상      : 200
SQLi      : 403
XSS       : 403
LFI       : 403
BadBot UA : 403
```

브라우저에서도 `http://<AGW 공인 IP>/campaigns?search=' OR '1'='1`을 열어 **403 Forbidden** 화면을 확인합니다.

![브라우저 403](images/08-01-waf-403-browser.png)

> 🗣️ 403 응답 본문의 `Microsoft-Azure-Application-Gateway/v2`는 **요청이 앱까지 가지 않고 AGW에서 차단**됐다는 뜻입니다.

## 8-2. Log Analytics에서 WAF 로그 분석

1. `log-hfn-userXX` → `로그` → (시작 창 닫기) → 오른쪽 위 모드를 **`KQL 모드`** 로 바꿉니다.
2. 아래 쿼리를 붙여 넣고 `실행`을 클릭합니다. 로그가 들어오기까지 **2~5분** 걸릴 수 있습니다.

> ℹ️ 모듈 6에서 진단 설정 대상 테이블을 **리소스별**로 선택했으므로 WAF 로그는 `AGWFirewallLogs`, 액세스 로그는 `AGWAccessLogs` 테이블에 들어갑니다. (`Azure 진단`을 선택했다면 `AzureDiagnostics | where Category == "ApplicationGatewayFirewallLog"`를 사용합니다.)

### ① WAF 차단/탐지 이벤트

```kusto
// WAF 차단/탐지 이벤트 (오탐성 920350 제외)
AGWFirewallLogs
| where TimeGenerated > ago(30m)
| where RuleId != "920350"
| project TimeGenerated, RequestUri, RuleId, Action, Message
| order by TimeGenerated desc
```

![WAF 로그](images/08-02-kql-waf.png)

### ② 규칙별 차단/탐지 건수

```kusto
// 규칙별 차단/탐지 건수
AGWFirewallLogs
| where TimeGenerated > ago(1h)
| where RuleId != "920350"
| summarize Count = count() by RuleId, Action, Message
| order by Count desc
```

![규칙별 건수](images/08-03-kql-waf-summary.png)

리허설에서 확인한 대표 규칙:

| RuleId | Action | Message | 공격 |
| --- | --- | --- | --- |
| 942100 | Matched | SQL Injection Attack Detected via libinjection | SQLi |
| 941100 / 941110 / 941160 | Matched | XSS Attack Detected / Script Tag Vector / HTML Injection | XSS |
| 930100 / 930110 / 930120 | Matched | Path Traversal Attack (/../) / OS File Access Attempt | LFI |
| **949110** | **Blocked** | Inbound Anomaly Score Exceeded (Total Score: N) | 위 규칙 점수 합계가 임계값 초과 → 차단 |
| **BlockBadBot** | **Blocked** | Access denied with code 403. Pattern match badbot ... | 사용자 지정 규칙 |

> 🗣️ **이상 점수(Anomaly Scoring)**: DRS 2.x는 개별 규칙이 `Matched`로 점수를 쌓고, 합계가 임계값(기본 5)을 넘으면 **949110**이 최종적으로 `Blocked`합니다. 사용자 지정 규칙은 점수와 관계없이 즉시 차단합니다.
>
> 💡 **920350 (Host header is a numeric IP address)**: AGW에 **IP로 접속**해서 생기는 경고입니다. 점수가 낮아 단독으로는 차단되지 않으며, 운영에서는 도메인 + HTTPS 수신기를 쓰면 사라집니다. 부하 테스트 중 수십만 건이 기록되므로 쿼리에서 제외했습니다.

### ③ AGW 액세스 로그 – 응답 코드 분포

```kusto
// AGW Access Log - 응답 코드 분포 (부하 테스트 + 공격 테스트)
AGWAccessLogs
| where TimeGenerated > ago(1h)
| summarize Count = count() by HttpStatus
| order by Count desc
```

![응답 코드 분포](images/08-04-kql-agw-status.png)

> 💡 모듈 7의 첫 부하 테스트에서 503이 대량으로 보였다면 이 쿼리로 바로 확인할 수 있습니다(`ServerStatus`가 503이면 백엔드 앱이 반환한 것).

### ④ Container Apps Scale 이벤트

```kusto
// Container Apps 시스템 로그 - Scale 이벤트
ContainerAppSystemLogs_CL
| where ContainerAppName_s == "ca-signage-hub"
| where TimeGenerated > ago(1h)
| where Reason_s in ("SuccessfulRescale", "AssigningReplica")
| project TimeGenerated, Reason_s, Log_s
| order by TimeGenerated desc
```

![Scale 이벤트](images/08-05-kql-aca-scale.png)

리허설 결과(아래에서 위로 시간순):

```text
ca-signage-hub has been scaled to 3 by the scaler: http-scaler.
ca-signage-hub has been scaled to 9 by the scaler: http-scaler.
ca-signage-hub has been scaled to 10 by the scaler: http-scaler.
New size: 5; reason: All metrics below target          ← 부하 종료 + 휴지 기간 300초 후
Scale down to 1 as all metrics below target
```

> ℹ️ 모듈 4에서 로그 대상을 **Azure 로그 분석 (Legacy)** 로 골랐기 때문에 테이블 이름이 `ContainerAppSystemLogs_CL` / `ContainerAppConsoleLogs_CL`(열 이름 `_s` 접미사)입니다.

## 8-3. (선택) 검색(Detection) ↔ 방지(Prevention) 비교

1. `wafp-hfn-userXX` → `개요` → **`검색 모드로 전환`**
2. 8-1의 ② SQLi를 다시 실행합니다 → **200** (차단되지 않고 로그에 `Matched`/`Detected`로만 남음)
3. 앱은 **파라미터 바인딩**을 쓰므로 실제 Injection은 일어나지 않고 검색 결과만 비어 있습니다(**심층 방어**: WAF + 안전한 코드).
4. 다시 **`방지 모드로 전환`** 합니다.

> 🗣️ **운영 팁**: 처음 도입할 때는 검색 모드로 1~2주 운영하며 오탐(False Positive)을 분석하고 `제외(Exclusion)` 규칙을 정리한 뒤 방지 모드로 전환합니다.

<details>
<summary>⌨️ CLI로 같은 쿼리 실행</summary>

```bash
source ~/hfn-lab.env
LAW_CID=$(az monitor log-analytics workspace show -g $RG -n $LAW --query customerId -o tsv)
az monitor log-analytics query -w $LAW_CID -o table --analytics-query '
AGWFirewallLogs
| where TimeGenerated > ago(1h) and RuleId != "920350"
| summarize Count = count() by RuleId, Action, Message
| order by Count desc'
```

</details>

---

⬅️ 이전: [7. Auto Scale 구성 및 부하 테스트](../7.%20Auto%20Scale%20구성%20및%20부하%20테스트/README.md) | ➡️ 다음: [9. 정리](../9.%20정리/README.md)
