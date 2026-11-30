# 4. Container Apps 배포 (퍼블릭 엔드포인트) + 동작 확인

> ⏱ 20분 | ACR 이미지로 Container App을 배포하고, DB 암호를 Key Vault 참조로 연결한 뒤 **AGW를 붙이기 전에 퍼블릭 URL로 앱 동작을 먼저 확인**합니다.

나중에 문제가 생기면 앱 문제인지 네트워크(Private Endpoint·AGW) 문제인지 나눠서 볼 수 있도록, 여기서 앱·이미지·Key Vault·DB 연결을 모두 확인하고 넘어갑니다.

| 만드는 것 | 이름 | AWS 비교 |
| --- | --- | --- |
| Log Analytics 작업 영역 | `log-hfn-userXX` | CloudWatch Logs |
| Container Apps 환경 (VNet 통합, 외부) | `cae-hfn-userXX` | ECS Cluster (Fargate) + VPC |
| Container App | `ca-signage-hub` | ECS Service + ALB |

## 4-1. Log Analytics 작업 영역 생성

1. 상단 검색창에서 `Log Analytics 작업 영역` → `만들기`를 클릭합니다.
2. 리소스 그룹 `rg-hfn-lab-userXX`, 이름 `log-hfn-userXX`, 지역 `Korea Central`을 입력하고 `검토 + 만들기` → `만들기`를 클릭합니다.

   ![Log Analytics](images/04-01-law.png)

## 4-2. Container App + 환경 생성

1. 상단 검색창에서 `컨테이너 앱` → `만들기` → `컨테이너 앱`을 클릭합니다.
2. `기본` 탭
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 컨테이너 앱 이름: `ca-signage-hub`
   - 배포 원본: `컨테이너 이미지`
   - 지역: `Korea Central`
   - Container Apps 환경: `새 환경 만들기`

   ![컨테이너 앱 기본](images/04-02-aca-basics.png)

3. `Container Apps 환경 만들기` 화면
   - `기본 사항`: 환경 이름 `cae-hfn-userXX`, 영역 중복 `사용 안 함`

     ![환경 기본 사항](images/04-03-aca-env-basics.png)

   - `모니터링`: 로그 대상 **Azure 로그 분석 (Legacy)** → `log-hfn-userXX`

     ![환경 모니터링](images/04-04-aca-env-monitoring.png)

     > ℹ️ Portal에 "Log Analytics is a legacy logging destination" 안내가 보이지만 실습에서는 이 옵션을 씁니다. 설정이 간단하고 모듈 8의 KQL(`ContainerAppConsoleLogs_CL`, `ContainerAppSystemLogs_CL`)을 바로 쓸 수 있습니다.

   - `네트워킹`
     - 공용 네트워크 액세스: **사용**
     - 자체 가상 네트워크 사용: **예** → 가상 네트워크 `vnet-hfn-userXX`, 서브넷 `snet-aca`
     - 가상 IP: **외부**
     - 프라이빗 엔드포인트 사용: `아니요` (공용 액세스가 켜져 있으면 선택할 수 없습니다. 모듈 5에서 추가합니다.)

     ![환경 네트워킹](images/04-05-aca-env-networking.png)

   - `만들기`를 클릭해 컨테이너 앱 마법사로 돌아옵니다.

4. `컨테이너` 탭
   - 빠른 시작 이미지 사용: **해제**
   - 이미지 원본: **Azure Container Registry**
   - 레지스트리 `acrhfnuserXX<suffix>.azurecr.io` / 이미지 `hfn-signage-hub` / 이미지 태그 `1.0`
   - 인증 유형: **관리 ID** → 관리 ID **`시스템 할당 ID (환경)`** (필수 역할 할당 `ACR 끌어오기`가 자동으로 부여됩니다)

   ![컨테이너 이미지](images/04-06-aca-container-image.png)

   > ⚠️ **리허설 결과**: 마법사의 관리 ID 목록에는 `시스템 할당 ID (환경)`만 나오고 모듈 3에서 만든 `id-hfn-userXX`는 선택할 수 없었습니다. 이미지는 환경 ID로 가져오고, `id-hfn-userXX`는 4-3에서 **Key Vault 참조용**으로 앱에 붙입니다.

   - 워크로드 프로필: `Consumption`, CPU 및 메모리: `0.5 CPU 코어, 1 Gi 메모리`
   - 환경 변수 (암호는 4-3에서 Key Vault 참조로 추가)

   | 이름 | 값 |
   | --- | --- |
   | `PGHOST` | `pg-hfn-userXX-xxxxx.postgres.database.azure.com` |
   | `PGPORT` | `5432` |
   | `PGDATABASE` | `signagedb` |
   | `PGUSER` | `hfnadmin` |
   | `PGSSLMODE` | `require` |
   | `SIMULATED_LATENCY_MS` | `100` |

   ![컨테이너 환경 변수](images/04-07-aca-container-env.png)

5. `수신` 탭
   - 수신: **사용**
   - 수신 트래픽: **어디서나 트래픽 허용**
   - 수신 유형: `HTTP` / 전송: `자동` / 안전하지 않은 연결: 해제 / 대상 포트: **`8000`**

   ![수신](images/04-08-aca-ingress.png)

6. `검토 + 만들기`에서 설정을 확인하고 `만들기`를 클릭합니다. ⏳ 환경 생성까지 5~10분 정도 걸립니다.

   ![검토](images/04-09-aca-review.png)

7. 배포가 끝나면 `리소스로 이동`을 클릭합니다. `개요`에서 **애플리케이션 URL**을 확인합니다.

   ![개요](images/04-10-aca-overview.png)

> 🗣️ **배포 대기 중 설명**
> - 가상 IP `외부` + 공용 네트워크 액세스 `사용`이면 인터넷에서 바로 접속됩니다. 동작을 확인한 뒤 모듈 5에서 **공용 네트워크 액세스만 `사용 안 함`으로 바꾸고 Private Endpoint를 붙입니다**. 환경을 다시 만들 필요가 없습니다.
> - 가상 IP `내부`는 만든 뒤 `외부`로 바꿀 수 없습니다. 그래서 "먼저 공개 확인 → 나중에 비공개" 흐름에서는 `외부`로 만듭니다.
> - VNet 통합은 **아웃바운드**(앱 → PostgreSQL Private Endpoint)에 필요합니다. 인바운드 공개 여부와는 별개입니다.

> 💡 첫 리비전에는 아직 `PGPASSWORD`가 없어서 DB에 연결하지 못하고 5초마다 다시 시도합니다(화면에 "서비스 점검 중" 표시). 4-3에서 Secret을 연결하면 해결됩니다.

## 4-3. Key Vault 참조 Secret 연결

### ① 앱에 사용자 할당 ID 추가

1. `ca-signage-hub` → 왼쪽 `보안` > `ID` → **`사용자 할당`** 탭 → `+ 추가`
2. `id-hfn-userXX`를 선택하고 `추가`를 클릭합니다.

   ![사용자 할당 ID](images/04-13-aca-identity.png)

### ② Key Vault 참조 비밀 추가

1. 왼쪽 `설정` > `비밀` → `+ 추가`
   - 키: `pg-password`
   - 유형: **Key Vault 참조**
   - Key Vault 비밀 URL: `https://kv-hfn-userXX-xxxxx.vault.azure.net/secrets/pg-password` (**버전 없는 URI**)
   - 관리 ID: `id-hfn-userXX`
2. `추가`를 클릭합니다.

   ![Key Vault 참조 비밀 추가](images/04-14-aca-add-kv-secret.png)

3. 비밀 목록에 `pg-password`가 보이면 완료입니다.

   ![비밀 목록](images/04-11-aca-secrets.png)

> ℹ️ 비밀 값은 Container Apps에 복사되지 않습니다. 앱이 `id-hfn-userXX`로 Key Vault(모듈 3의 Private Endpoint 경유)에서 읽어 옵니다. 모듈 3에서 이 ID에 `Key Vault 비밀 사용자` 역할을 준 이유입니다.

### ③ 환경 변수 `PGPASSWORD`를 비밀 참조로 추가

1. 왼쪽 `앱` > `컨테이너` → **`환경 변수`** 탭 → `+ 추가`
   - 이름 `PGPASSWORD` / 원본 **`비밀 참조`** / 값 `pg-password`
2. **`새 수정 버전으로 저장`** 을 클릭해 새 리비전을 배포합니다.

   ![환경 변수 비밀 참조](images/04-12-aca-containers-env.png)

3. 왼쪽 `앱` > `리비전 및 복제본`에서 새 리비전이 **실행 중**인지 확인합니다.

   ![리비전](images/04-15-aca-revisions.png)

> 🗣️ ECS Task Definition의 `secrets.valueFrom`(Secrets Manager ARN) + Task IAM Role 조합이 Azure에서는 **Container Apps Key Vault 참조 + Managed Identity**입니다.

## 4-4. 퍼블릭 엔드포인트로 동작 확인

1. `개요`의 **애플리케이션 URL**(`https://ca-signage-hub.<고유 이름>.koreacentral.azurecontainerapps.io`)을 클릭합니다.
2. ✅ HFN Signage Hub 대시보드가 보입니다.
3. ✅ 화면 하단 상태 바를 확인합니다.
   - `Served by`: 복제본 이름
   - `Client IP (X-Forwarded-For)`: 내 공인 IP (`via Application Gateway` 표시 없음 → 직접 접속)
   - `DB pg-hfn-...postgres.database.azure.com → 10.10.10.x` + `Private Endpoint` ← 앱은 이미 Private Endpoint로 DB에 접속 중

   ![퍼블릭 대시보드](images/04-16-app-public-dashboard.png)

4. `캠페인` 메뉴에서 DB에 저장된 광고 캠페인 목록도 확인합니다.

   ![캠페인](images/04-17-app-public-campaigns.png)

5. Cloud Shell에서도 확인합니다.

```bash
source ~/hfn-lab.env
export APP_FQDN=$(az containerapp show -g $RG -n $APP --query properties.configuration.ingress.fqdn -o tsv)
echo "export APP_FQDN=$APP_FQDN" >> ~/hfn-lab.env
curl -s https://$APP_FQDN/readyz; echo
curl -s https://$APP_FQDN/api/info | jq .
```

리허설 결과 (공인 IP는 `x.x.x.x`로 가림):

```json
{"status":"ready","db_version":"PostgreSQL 16.15 on x86_64-pc-linux-gnu, compiled by gcc (GCC) 13.2.0, 64-bit"}
```

```json
{
  "app": "HFN Signage Hub",
  "version": "1.0.0",
  "served_by": "ca-signage-hub--0000001-76bc867f75-ggs6g",
  "revision": "ca-signage-hub--0000001",
  "client_ip": "x.x.x.x",
  "via_app_gateway": false,
  "db_host": "pg-hfn-user00-8f38d.postgres.database.azure.com",
  "db_resolved_ips": ["10.10.10.5"],
  "db_private": true,
  "db_ready": true,
  "db_error": null
}
```

6. 왼쪽 `모니터링` > `로그 스트림`에서 앱 시작 로그를 확인합니다.
   - ✅ `DB connected: pg-hfn-... (10.10.10.x)` / `schema initialized` / `seed completed`

   ![로그 스트림](images/04-18-aca-logstream.png)

✅ 여기까지 성공하면 **ACR 이미지, Key Vault 연동, DB Private Endpoint 연결이 모두 정상**입니다. 이후 문제는 네트워크 경로(모듈 5~6)에서만 찾으면 됩니다.

<details>
<summary>⌨️ CLI 따라잡기</summary>

Portal 마법사와 같게 이미지 Pull은 환경의 시스템 할당 ID로, Key Vault 참조는 `id-hfn-userXX`로 구성합니다.

```bash
source ~/hfn-lab.env
az monitor log-analytics workspace create -g $RG -n $LAW -l $LOCATION
LAW_CID=$(az monitor log-analytics workspace show -g $RG -n $LAW --query customerId -o tsv)
LAW_KEY=$(az monitor log-analytics workspace get-shared-keys -g $RG -n $LAW --query primarySharedKey -o tsv)
ACA_SUBNET_ID=$(az network vnet subnet show -g $RG --vnet-name $VNET -n snet-aca --query id -o tsv)

az containerapp env create -g $RG -n $ACA_ENV -l $LOCATION \
  --infrastructure-subnet-resource-id $ACA_SUBNET_ID \
  --enable-workload-profiles \
  --logs-workspace-id $LAW_CID --logs-workspace-key $LAW_KEY

UAMI_ID=$(az identity show -g $RG -n $UAMI --query id -o tsv)
KV_SECRET_URI="https://${KV}.vault.azure.net/secrets/pg-password"

# 모듈 3에서 UAMI에 AcrPull을 줬으므로 CLI에서는 UAMI 하나로 Pull + Key Vault 참조를 처리합니다.
az containerapp create -g $RG -n $APP --environment $ACA_ENV \
  --image $ACR.azurecr.io/$IMAGE \
  --registry-server $ACR.azurecr.io --registry-identity $UAMI_ID \
  --user-assigned $UAMI_ID \
  --target-port 8000 --ingress external --cpu 0.5 --memory 1.0Gi \
  --secrets "pg-password=keyvaultref:${KV_SECRET_URI},identityref:${UAMI_ID}" \
  --env-vars PGHOST=$PG.postgres.database.azure.com PGPORT=5432 PGDATABASE=$PG_DB \
             PGUSER=$PG_ADMIN PGPASSWORD=secretref:pg-password PGSSLMODE=require \
             SIMULATED_LATENCY_MS=100
```

Portal로 앱을 만든 뒤 4-3만 CLI로 할 때(리허설에서 실제 사용한 명령):

```bash
source ~/hfn-lab.env
UAMI_ID=$(az identity show -g $RG -n $UAMI --query id -o tsv)
KV_SECRET_URI="https://${KV}.vault.azure.net/secrets/pg-password"
az containerapp identity assign -g $RG -n $APP --user-assigned $UAMI_ID
az containerapp secret set -g $RG -n $APP \
  --secrets "pg-password=keyvaultref:${KV_SECRET_URI},identityref:${UAMI_ID}"
az containerapp update -g $RG -n $APP --set-env-vars PGPASSWORD=secretref:pg-password
```

</details>

---

⬅️ 이전: [3. ACR 이미지 업로드 및 Key Vault 구성](../3.%20ACR%20이미지%20업로드%20및%20Key%20Vault%20구성/README.md) | ➡️ 다음: [5. Container Apps 비공개 전환](../5.%20Container%20Apps%20비공개%20전환/README.md)
