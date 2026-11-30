# 6. Application Gateway WAF v2 구성

> ⏱ 30분 | 인터넷에 공개되는 유일한 진입점으로 **Application Gateway WAF v2**를 `snet-agw`에 배포하고, 모듈 5에서 만든 Container Apps 환경 Private Endpoint로 트래픽을 보냅니다.

| 만드는 것 | 이름 | AWS 비교 |
| --- | --- | --- |
| Application Gateway (WAF V2) | `agw-hfn-userXX` | ALB |
| WAF 정책 | `wafp-hfn-userXX` | AWS WAF Web ACL |
| 공용 IP | `pip-agw-hfn-userXX` | ALB DNS / EIP |

```mermaid
flowchart LR
    U[인터넷 사용자] -->|HTTP 80| AGW
    subgraph VNet["vnet-hfn-userXX"]
        AGW["agw-hfn-userXX<br/>WAF v2 (snet-agw)"] -->|"HTTPS 443<br/>Host: ca-signage-hub.xxx"| PE["환경 PE<br/>10.10.10.x"]
        PE --> APP["ca-signage-hub"]
        APP --> PG["PostgreSQL PE<br/>10.10.10.5"]
    end
```

## 6-0. (리허설 이슈) `snet-agw` NSG 확인

> ⚠️ **리허설 이슈**: 리허설 구독은 거버넌스 자동화가 `snet-agw`에 NSG(`vnet-hfn-userXX-snet-agw-nsg-koreacentral`)를 **자동으로 붙였습니다**. 기본 규칙만 있는 NSG는 AGW v2 필수 포트를 막기 때문에 마법사의 `서브넷` 항목에 아래 오류가 표시됩니다.
>
> `네트워크 보안 그룹 ... 는 포트 65200~65535에서 서브넷 snet-agw까지 들어오는 인터넷 트래픽을 차단합니다. V2 Sku가 있는 애플리케이션 게이트웨이에는 이 기능이 허용되지 않습니다.`
>
> 이 경우 NSG에 인바운드 규칙 2개를 추가한 뒤 마법사의 가상 네트워크를 다시 선택합니다.

```bash
source ~/hfn-lab.env
az network vnet show -g $RG -n $VNET --query name -o tsv   # 먼저 VNet 이름이 맞는지 확인
NSG_ID=$(az network vnet subnet show -g $RG --vnet-name $VNET -n snet-agw --query networkSecurityGroup.id -o tsv)
if [ -z "$NSG_ID" ]; then
  echo "snet-agw에 NSG가 없습니다. 이 단계를 건너뜁니다."
else
  NSG=$(basename "$NSG_ID"); echo "NSG=$NSG"
  az network nsg rule create -g $RG --nsg-name $NSG -n AllowGatewayManager --priority 100 \
    --direction Inbound --access Allow --protocol Tcp \
    --source-address-prefixes GatewayManager --destination-port-ranges 65200-65535
  az network nsg rule create -g $RG --nsg-name $NSG -n AllowHttpInbound --priority 110 \
    --direction Inbound --access Allow --protocol Tcp \
    --source-address-prefixes Internet --destination-port-ranges 80 443
fi
```

## 6-1. Application Gateway 생성

1. 상단 검색창에서 `애플리케이션 게이트웨이` → `만들기`를 클릭합니다.

### ① 기본 사항

- 리소스 그룹 `rg-hfn-lab-userXX`, 게이트웨이 이름 `agw-hfn-userXX`, 지역 `Korea Central`
- 계층: **WAF V2**
- 자동 크기 조정: **예** / 최소 인스턴스 `1` / 최대 인스턴스 `3`
- WAF 정책: `새로 만들기` → 이름 `wafp-hfn-userXX` → `확인`

  ![기본 사항](images/06-01-agw-basics.png)

  ![WAF 정책 새로 만들기](images/06-02-agw-waf-policy-new.png)

- 가상 네트워크 `vnet-hfn-userXX` / 서브넷 **`snet-agw(10.10.1.0/24)`** (`snet-aca`는 위임 서브넷이라 `지원되지 않습니다`로 표시됩니다)

  ![가상 네트워크](images/06-01b-agw-basics-vnet.png)

### ② 프런트 엔드

- 프런트 엔드 IP 형식: `공용`
- 공용 IPv4 주소: `새로 추가` → 이름 `pip-agw-hfn-userXX` → `확인` (표준 SKU, 정적, 영역 중복)

  ![프런트 엔드](images/06-03-agw-frontend.png)

### ③ 백 엔드

- `백 엔드 풀 추가` → 이름 `pool-aca`
- 대상 유형 `IP 주소 또는 FQDN` / 대상: **Container App FQDN** (`ca-signage-hub.<환경 고유 이름>.koreacentral.azurecontainerapps.io`, Cloud Shell에서 `echo $APP_FQDN`)

  ![백 엔드 풀](images/06-04-agw-backend-pool.png)

> 💡 AGW는 VNet에 연결된 프라이빗 DNS 영역(모듈 5)으로 이 FQDN을 **환경 Private Endpoint IP(10.10.10.x)** 로 확인합니다.

### ④ 구성 – 라우팅 규칙

`회람 규칙 추가`(라우팅 규칙)를 클릭합니다.

- 규칙 이름 `rule-aca`, 우선 순위 `100`
- **`수신기`** 탭: 수신기 이름 `listener-http`, 프런트 엔드 IP `공용 IPv4`, 프로토콜 `HTTP`, 포트 `80`, 수신기 유형 `기본`

  ![수신기](images/06-05-agw-listener.png)

- **`백 엔드 대상`** 탭: 대상 유형 `백 엔드 풀` → `pool-aca`, 백 엔드 설정 `새로 추가`

  | 항목 | 값 |
  | --- | --- |
  | 백 엔드 설정 이름 | `bes-aca-https` |
  | 백 엔드 프로토콜 / 포트 | **HTTPS** / `443` |
  | 백엔드 인증서 유효성 검사 / 발급자 | `유효성 검사 완료` / **공용 CA** |
  | 새 호스트 이름으로 재정의 | **예** |
  | 호스트 이름 재정의 | **백 엔드 대상에서 호스트 이름 선택** |
  | 사용자 지정 프로브 만들기 | `예` (자동, 6-2에서 경로 수정) |

  ![백 엔드 설정](images/06-06-agw-backend-settings.png)

  ![호스트 이름 재정의](images/06-07-agw-backend-settings-host.png)

  ![백 엔드 대상](images/06-08-agw-rule-backend-target.png)

- `추가`를 클릭하면 구성 화면에 프런트 엔드 → 규칙 → 백 엔드 풀이 연결됩니다.

  ![구성](images/06-09-agw-configuration.png)

> 🗣️ **핵심 포인트**: Container Apps 수신은 **Host 헤더**로 앱을 구분합니다. AGW가 원래 요청의 Host(공인 IP)를 그대로 넘기면 404가 납니다. 반드시 **백 엔드 대상 FQDN으로 호스트 이름을 재정의**합니다.

### ⑤ 검토 + 만들기

`WAF 모드: Detection`(검색)으로 표시됩니다. 6-4에서 방지 모드로 바꿉니다. `만들기` → ⏳ 약 5~10분.

![검토](images/06-10-agw-review.png)

> ⏳ **배포 대기 중**: 모듈 7의 **Azure Load Testing 리소스 생성**을 미리 진행해도 좋습니다.

배포가 끝나면 `개요`에서 **프런트 엔드 공용 IP 주소**를 확인합니다.

![AGW 개요](images/06-11-agw-overview.png)

## 6-2. 상태 프로브 경로를 `/healthz`로 변경

마법사가 자동으로 만든 프로브는 경로가 `/`입니다. `/`는 DB 조회가 포함된 대시보드라서 DB가 잠시 느리거나 멈추면 **AGW가 백 엔드 전체를 비정상으로 판단해 502**를 반환합니다. DB와 무관한 `/healthz`로 바꿉니다.

1. `agw-hfn-userXX` → `설정` > `상태 프로브` → `bes-aca-https...` 프로브 클릭
2. 경로 `/healthz` 입력 (프로토콜 HTTPS, 백 엔드 설정에서 호스트 이름 선택 `예` 유지)

   ![프로브 경로](images/06-12-agw-probe-healthz.png)

3. `테스트` → 상태가 ✅ 정상이면 `저장`

   ![프로브 테스트](images/06-13-agw-probe-test.png)

## 6-3. 백 엔드 상태와 접속 확인

1. `모니터링` > `백 엔드 상태`에서 ✅ **Healthy**를 확인합니다.

   ![백 엔드 상태](images/06-14-agw-backend-health.png)

2. 브라우저에서 `http://<AGW 공인 IP>/`에 접속합니다.
   - ✅ 하단 상태 바: `Client IP (X-Forwarded-For) <내 IP> via Application Gateway`
   - ✅ `DB pg-hfn-...postgres.database.azure.com → 10.10.10.5 Private Endpoint`

   ![AGW 경유 대시보드](images/06-15-app-dashboard-agw.png)

3. `http://<AGW 공인 IP>/api/info`에서 `via_app_gateway: true`를 확인합니다.

   ![AGW 경유 api/info](images/06-16-app-info-agw.png)

4. 앱 URL(`https://$APP_FQDN`) 직접 접속은 여전히 **403(차단)** 입니다. → 인터넷에서 앱으로 들어오는 길은 **AGW 하나뿐**입니다.

```bash
source ~/hfn-lab.env
export AGW_IP=$(az network public-ip show -g $RG -n $AGW_PIP --query ipAddress -o tsv)
echo "export AGW_IP=$AGW_IP" >> ~/hfn-lab.env
curl -s http://$AGW_IP/api/info | jq '{via_app_gateway, db_resolved_ips, db_private}'
curl -s -o /dev/null -w "direct: %{http_code}\n" https://$APP_FQDN/healthz
```

리허설 결과:

```text
{ "via_app_gateway": true, "db_resolved_ips": ["10.10.10.5"], "db_private": true }
direct: 403
```

## 6-4. WAF 정책 – 방지(Prevention) 모드

1. 상단 검색창에서 `Web Application Firewall 정책(WAF)` → `wafp-hfn-userXX`
2. `개요`에서 정책 모드가 **검색**인 것을 확인하고, 상단 **`방지 모드로 전환`** 을 클릭합니다.

   ![WAF 검색 모드](images/06-17-waf-overview-detection.png)

3. 정책 모드가 **방지**로 바뀌었는지 확인합니다.

   ![WAF 방지 모드](images/06-18-waf-overview-prevention.png)

4. `설정` > `관리형 규칙`에서 ✅ **Microsoft_DefaultRuleSet_2.2**가 적용되어 있는지 확인합니다.

   ![관리형 규칙](images/06-19-waf-managed-rules.png)

> ℹ️ 최신 Portal에서는 `정책 설정` 화면에 모드 선택이 없고, **개요의 `방지 모드로 전환`/`검색 모드로 전환` 버튼**으로 바꿉니다.
>
> 🗣️ 검색 모드는 로그만 남기고 차단하지 않습니다. 운영 도입 시에는 검색 모드로 오탐을 먼저 확인한 뒤 방지 모드로 전환합니다.

## 6-5. 사용자 지정 규칙 – 악성 봇 차단

1. WAF 정책 → `설정` > `사용자 지정 규칙` → `+ 사용자 지정 규칙 추가`
   - 사용자 지정 규칙 이름 `BlockBadBot`, 규칙 사용 ✅, 규칙 작업 `트래픽 거부`, 우선 순위 `10`, 규칙 유형 `시합`(Match)
2. `+ 조건 추가`
   - 일치 유형 `문자열`, 일치 변수 **요청 헤더**, 헤더 이름 `User-Agent`
   - 작업 `입니다`, 연산자 **다음을 포함함**, 일치 값 `badbot`, 변환 **소문자**
   - `저장`

   ![조건 추가](images/06-20-waf-custom-rule-condition.png)

3. 규칙 화면에서 `저장` → 목록에서 다시 **`저장`** 을 클릭합니다(두 번 저장해야 정책에 반영).

   ![사용자 지정 규칙](images/06-21-waf-custom-rule.png)

빠른 확인:

```bash
source ~/hfn-lab.env
curl -s -o /dev/null -w "normal: %{http_code}\n" http://$AGW_IP/
curl -s -o /dev/null -w "badbot: %{http_code}\n" -A "BadBot/1.0" http://$AGW_IP/
curl -s -o /dev/null -w "sqli:   %{http_code}\n" "http://$AGW_IP/campaigns?q=1%27%20OR%20%271%27=%271"
```

리허설 결과: `normal: 200` / `badbot: 403` / `sqli: 403`

## 6-6. 진단 설정 (WAF·Access 로그 → Log Analytics)

1. `agw-hfn-userXX` → `모니터링` > `진단 설정` → `+ 진단 설정 추가`
   - 진단 설정 이름 `diag-agw`
   - 로그: 범주 그룹 **allLogs** ✅ / 메트릭: **AllMetrics** ✅
   - `Log Analytics 작업 영역에 보내기` ✅ → **`log-hfn-userXX`**
   - 대상 테이블: **리소스별** (기본값, `AGWAccessLogs` / `AGWFirewallLogs` 테이블)
2. `저장`

   ![진단 설정](images/06-22-agw-diagnostics.png)

> ⚠️ 작업 영역 목록의 기본 선택값이 다른 작업 영역일 수 있습니다. 반드시 **`log-hfn-userXX`** 를 고릅니다.

<details>
<summary>⌨️ CLI 따라잡기</summary>

```bash
source ~/hfn-lab.env
APP_FQDN=$(az containerapp show -g $RG -n $APP --query properties.configuration.ingress.fqdn -o tsv)

az network application-gateway waf-policy create -g $RG -n $WAF_POLICY -l $LOCATION \
  --type Microsoft_DefaultRuleSet --version 2.2
az network application-gateway waf-policy policy-setting update -g $RG --policy-name $WAF_POLICY \
  --mode Prevention --state Enabled --request-body-check true

az network public-ip create -g $RG -n $AGW_PIP -l $LOCATION --sku Standard --allocation-method Static

az network application-gateway create -g $RG -n $AGW -l $LOCATION \
  --sku WAF_v2 --min-capacity 1 --max-capacity 3 \
  --vnet-name $VNET --subnet snet-agw --public-ip-address $AGW_PIP \
  --waf-policy $WAF_POLICY --priority 100 \
  --frontend-port 80 --servers $APP_FQDN \
  --http-settings-protocol Https --http-settings-port 443

az network application-gateway probe create -g $RG --gateway-name $AGW -n probe-aca-healthz \
  --protocol Https --path /healthz --host-name-from-http-settings true \
  --interval 30 --timeout 30 --threshold 3
az network application-gateway http-settings update -g $RG --gateway-name $AGW \
  -n appGatewayBackendHttpSettings --host-name-from-backend-pool true --probe probe-aca-healthz

az network application-gateway waf-policy custom-rule create -g $RG --policy-name $WAF_POLICY \
  -n BlockBadBot --priority 10 --rule-type MatchRule --action Block
az network application-gateway waf-policy custom-rule match-condition add -g $RG \
  --policy-name $WAF_POLICY -n BlockBadBot \
  --match-variables RequestHeaders.User-Agent --operator Contains \
  --values badbot --transforms Lowercase

AGW_ID=$(az network application-gateway show -g $RG -n $AGW --query id -o tsv)
LAW_ID=$(az monitor log-analytics workspace show -g $RG -n $LAW --query id -o tsv)
az monitor diagnostic-settings create -n diag-agw --resource $AGW_ID --workspace $LAW_ID \
  --export-to-resource-specific true \
  --logs '[{"categoryGroup":"allLogs","enabled":true}]' \
  --metrics '[{"category":"AllMetrics","enabled":true}]'

az network application-gateway show-backend-health -g $RG -n $AGW \
  --query "backendAddressPools[].backendHttpSettingsCollection[].servers[].{addr:address,health:health}" -o table
```

</details>

## 🛠️ 트러블슈팅 (리허설에서 실제로 겪은 것)

| 증상 | 원인 | 해결 |
| --- | --- | --- |
| 마법사 서브넷 오류 `포트 65200~65535 ... 차단` | 거버넌스가 `snet-agw`에 NSG 자동 연결 | 6-0의 NSG 규칙 2개 추가 |
| 백 엔드 `Unhealthy`, 프로브 로그 `503` | 프로브 경로 `/`가 DB를 조회하는데 **PostgreSQL이 중지됨** | `az postgres flexible-server start ...` + 프로브 경로 `/healthz` |
| 브라우저 `502 Bad Gateway` | 백 엔드 전체 비정상 | `백 엔드 상태` 화면의 상세 메시지 확인 |
| `백 엔드 상태` 조회 시 `... is in Stopping state` | 거버넌스 자동화가 야간에 AGW를 **중지** | `az network application-gateway start -g $RG -n $AGW` |

> ⚠️ **리허설 구독 주의**: 리허설 구독에서는 외부 자동화가 자정(KST) 무렵 **PostgreSQL과 AGW를 자동 중지**했습니다. 워크숍 당일에는 실습 시작 전에 상태를 확인합니다.
>
> ```bash
> az postgres flexible-server show -g $RG -n $PG --query state -o tsv               # Ready
> az network application-gateway show -g $RG -n $AGW --query operationalState -o tsv  # Running
> ```

---

⬅️ 이전: [5. Container Apps 비공개 전환](../5.%20Container%20Apps%20비공개%20전환/README.md) | ➡️ 다음: [7. Auto Scale 구성 및 부하 테스트](../7.%20Auto%20Scale%20구성%20및%20부하%20테스트/README.md)
