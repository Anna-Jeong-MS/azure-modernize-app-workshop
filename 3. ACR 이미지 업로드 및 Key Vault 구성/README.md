# 3. Container Registry 이미지 업로드 + Key Vault + Managed Identity

> ⏱ 20분 | 데모 앱 이미지를 ACR에 올리고, DB 암호를 Key Vault에 저장하고, Container App이 쓸 ID와 권한을 준비합니다.

| 만드는 것 | 이름 | AWS 비교 |
| --- | --- | --- |
| Azure Container Registry | `acrhfnuserXX<suffix>` | ECR |
| 사용자 할당 Managed Identity | `id-hfn-userXX` | ECS Task IAM Role |
| Key Vault (+ Private Endpoint) | `kv-hfn-userXX-<suffix>` | Secrets Manager (+ Interface Endpoint) |

## 3-1. Container Registry 생성

1. 상단 검색창에서 `컨테이너 레지스트리` → `만들기`를 클릭합니다.
2. `기본` 탭을 아래와 같이 설정합니다.
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 레지스트리 이름: `acrhfnuserXX<suffix>` (Cloud Shell에서 `echo $ACR`)
   - 위치: `Korea Central`
   - 가격 책정 플랜: **기본(Basic)**

   ![ACR 만들기](images/03-01-acr-create.png)

3. `검토 + 만들기` → `만들기`를 클릭합니다(약 1분).

## 3-2. 이미지 빌드 & 업로드 (ACR Tasks)

로컬에 Docker가 없어도 ACR이 클라우드에서 Dockerfile을 빌드하고 바로 레지스트리에 올립니다(`linux/amd64`).

```bash
source ~/hfn-lab.env
cd ~/hfn-workshop
az acr build --registry $ACR --image $IMAGE ./app
```

리허설 결과(마지막 부분):

```text
Successfully pushed image: acrhfnuser008f38d.azurecr.io/hfn-signage-hub:1.0
Step ID: build marked as successful (elapsed time in seconds: 22.211455)
Step ID: push marked as successful (elapsed time in seconds: 24.432881)
- image:
    registry: acrhfnuser008f38d.azurecr.io
    repository: hfn-signage-hub
    tag: "1.0"
  runtime-dependency:
    registry: registry.hub.docker.com
    repository: library/python
    tag: 3.12-slim
Run ID: de2 was successful after 54s
```

> ⚠️ **리허설 이슈**: 레지스트리를 만든 직후 첫 빌드가 `lookup acrhfnuserXX....azurecr.io ... no such host`로 push 단계에서 실패했습니다. 새 레지스트리의 DNS가 퍼지는 데 시간이 걸린 것이므로 **1~2분 뒤 같은 명령을 다시 실행**하면 성공합니다.
>
> 💡 실습 구독에서 ACR Tasks가 막혀 있으면 강사가 공지한 이미지를 가져옵니다: `az acr import --name $ACR --source <강사 공지 이미지> --image $IMAGE`

Portal에서 ACR → `서비스` > `리포지토리` → `hfn-signage-hub`를 열어 태그 `1.0`을 확인합니다.

![리포지토리](images/03-03-acr-repository.png)

> 🗣️ `az acr build`는 "CodeBuild로 빌드해서 ECR에 push"하는 과정을 명령 한 줄로 처리합니다. 운영에서는 GitHub Actions/Azure DevOps 파이프라인에서 같은 명령을 씁니다.

## 3-3. 사용자 할당 Managed Identity 생성

1. 상단 검색창에서 `관리 ID` → `만들기`를 클릭합니다.
2. 리소스 그룹 `rg-hfn-lab-userXX`, 지역 `Korea Central`, 이름 `id-hfn-userXX`를 입력하고 `검토 + 만들기` → `만들기`를 클릭합니다.

   ![관리 ID](images/03-04-uami-create.png)

## 3-4. ACR Pull 권한 부여 (AcrPull)

1. ACR → `액세스 제어(IAM)` → `+ 추가` → `역할 할당 추가`를 클릭합니다.

   > ⚠️ 관리 ID(`id-hfn-userXX`)가 아니라 **ACR(`acrhfnuserXX...`)의 IAM**에서 추가합니다. 역할 목록은 리소스 종류에 맞는 역할만 보여 주므로, 관리 ID의 IAM에서는 `AcrPull`이 검색되지 않습니다.

2. `역할` 탭에서 `AcrPull`을 검색해 선택하고 `다음`을 클릭합니다.

   ![AcrPull 역할](images/03-05-acr-acrpull-role.png)

3. `구성원` 탭: 액세스 할당 대상 **관리 ID** → `+ 구성원 선택` → 관리 ID `사용자가 할당한 관리 ID` → `id-hfn-userXX` → `선택`

   ![AcrPull 구성원](images/03-06-acr-acrpull-member.png)

4. `검토 + 할당`을 두 번 클릭합니다.

> ℹ️ 모듈 4의 Portal 마법사는 이미지 Pull용 ID로 **환경의 시스템 할당 ID**를 쓰고 AcrPull을 자동으로 부여합니다. 여기서 준 UAMI의 AcrPull은 CLI 경로(`--registry-identity`)나 운영에서 ID를 하나로 통일할 때 사용합니다.

## 3-5. Key Vault 생성

1. 상단 검색창에서 `키 자격 증명 모음` → `만들기`를 클릭합니다.
2. `기본` 탭을 아래와 같이 설정합니다.
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 키 자격 증명 모음 이름: `kv-hfn-userXX-<suffix>` (`echo $KV`)
   - 지역: `Korea Central` / 가격 책정 계층: `표준`
   - 삭제된 자격 증명 모음 보존 일 수: `7` / 제거 보호: `사용 안 함`(실습용)

   ![KV 기본](images/03-07-kv-basics.png)

3. `액세스 구성` 탭: 권한 모델 **Azure 역할 기반 액세스 제어(권장)**

   ![KV 액세스 구성](images/03-08-kv-access-config.png)

4. `검토 + 만들기` → `만들기`를 클릭합니다.

## 3-6. Key Vault 권한 부여

RBAC 권한 모델에서는 Key Vault를 만든 사람도 Secret을 읽거나 쓸 수 없습니다. **관리 평면(리소스 관리)** 과 **데이터 평면(Secret 읽기·쓰기)** 권한이 나뉘어 있기 때문입니다.

Key Vault → `액세스 제어(IAM)` → `+ 추가` → `역할 할당 추가`를 두 번 진행합니다.

| 역할 (Portal 표시 이름) | 할당 대상 | 용도 |
| --- | --- | --- |
| `Key Vault 비밀 사용자` (Key Vault Secrets User) | 관리 ID → `id-hfn-userXX` | Container App이 Secret 읽기 |
| `Key Vault 비밀 책임자` (Key Vault Secrets Officer) | 사용자 → **본인 계정** | Secret 만들기 |

![비밀 사용자 → 관리 ID](images/03-09-kv-secrets-user-member.png)

![비밀 책임자 → 본인](images/03-10-kv-secrets-officer-member.png)

> ⏳ 역할 할당이 반영되기까지 1~2분 걸릴 수 있습니다.

## 3-7. Key Vault 네트워크 확인 (Private Endpoint)

Key Vault → `설정` > `네트워킹`을 확인합니다.

![KV 네트워킹](images/03-12-kv-networking.png)

> ⚠️ **리허설 이슈 – 공용 액세스 강제 차단**: 리허설 구독은 Azure Policy가 Key Vault의 **공용 액세스를 항상 `사용 안 함`으로 되돌렸습니다**(`모든 네트워크에서 공용 액세스 허용`으로 바꿔도 다시 꺼짐). 이 경우
> - Portal과 Cloud Shell에서 Secret 목록을 볼 수 없습니다(`이 콘텐츠를 볼 수 있는 권한이 없습니다` / `Connection is not an approved private link`).
> - Container App이 Key Vault에 닿을 수 있도록 **Key Vault용 Private Endpoint**를 `snet-pe`에 추가합니다(아래 CLI).
>
> 실습 구독에 이런 정책이 없다면 이 단계는 건너뛰어도 되지만, **운영 환경 권장 구성은 Key Vault도 Private Endpoint**입니다.

```bash
source ~/hfn-lab.env
KV_ID=$(az keyvault show -n $KV --query id -o tsv)
az network private-endpoint create -g $RG -n pe-kv-hfn-$USER_ID -l $LOCATION \
  --vnet-name $VNET --subnet snet-pe \
  --private-connection-resource-id $KV_ID --group-id vault \
  --connection-name pec-kv-hfn-$USER_ID
az network private-dns zone create -g $RG -n privatelink.vaultcore.azure.net
az network private-dns link vnet create -g $RG -n link-$VNET \
  --zone-name privatelink.vaultcore.azure.net \
  --virtual-network $VNET --registration-enabled false
az network private-endpoint dns-zone-group create -g $RG \
  --endpoint-name pe-kv-hfn-$USER_ID -n default \
  --private-dns-zone privatelink.vaultcore.azure.net --zone-name vault
```

`프라이빗 엔드포인트 연결` 탭에서 `pe-kv-hfn-userXX`가 **승인됨**인지 확인합니다(리허설: `10.10.10.4`).

![KV Private Endpoint](images/03-13-kv-private-endpoint.png)

## 3-8. DB 암호를 Secret으로 저장

**공용 액세스가 허용된 Key Vault라면 (Portal)**

1. Key Vault → `개체` > `비밀` → `+ 생성/가져오기`
2. 이름 `pg-password`, 비밀 값에 PostgreSQL 관리자 암호를 입력하고 `만들기`

   ![Secret 만들기](images/03-11-kv-secret-create.png)

**공용 액세스가 차단된 Key Vault라면 (Cloud Shell – ARM 관리 평면 사용)**

데이터 평면(`az keyvault secret set`)은 Private Endpoint 밖에서 막히지만, **ARM(관리 평면)으로 Secret 리소스를 만드는 것은 가능**합니다.

```bash
source ~/hfn-lab.env
KV_ID=$(az keyvault show -n $KV --query id -o tsv)
az rest --method put \
  --url "https://management.azure.com${KV_ID}/secrets/pg-password?api-version=2023-07-01" \
  --body "{\"properties\":{\"value\":\"${PG_PASSWORD}\"}}" -o none
az rest --method get \
  --url "https://management.azure.com${KV_ID}/secrets/pg-password?api-version=2023-07-01" \
  --query "{name:name,uri:properties.secretUri}" -o json
```

리허설 결과:

```json
{
  "name": "pg-password",
  "uri": "https://kv-hfn-user00-8f38d.vault.azure.net/secrets/pg-password"
}
```

📝 **출력된 `uri` 값을 메모장에 복사해 둡니다.** 모듈 4에서 Container App에 Key Vault 참조 비밀을 추가할 때 `Key Vault 비밀 URL`로 그대로 붙여 넣습니다.

➡️ 모듈 4에서는 **버전 없는 URI** `https://kv-hfn-userXX-xxxxx.vault.azure.net/secrets/pg-password`를 씁니다. 버전을 생략하면 Container Apps가 최신 버전을 주기적으로 다시 가져오므로, 암호를 바꿔도(회전) 앱 설정을 고칠 필요가 없습니다.

> 🗣️ ECS Task Definition의 `secrets.valueFrom`(Secrets Manager ARN) + Task IAM Role 조합이 Azure에서는 **Container Apps Key Vault 참조 + Managed Identity**입니다.

<details>
<summary>⌨️ CLI 따라잡기 (3-1 ~ 3-6)</summary>

```bash
source ~/hfn-lab.env
az acr create -g $RG -n $ACR -l $LOCATION --sku Basic
(cd ~/hfn-workshop && az acr build --registry $ACR --image $IMAGE ./app)

az identity create -g $RG -n $UAMI -l $LOCATION
UAMI_PRINCIPAL_ID=$(az identity show -g $RG -n $UAMI --query principalId -o tsv)
ACR_ID=$(az acr show -g $RG -n $ACR --query id -o tsv)
az role assignment create --assignee-object-id $UAMI_PRINCIPAL_ID --assignee-principal-type ServicePrincipal \
  --role AcrPull --scope $ACR_ID

az keyvault create -g $RG -n $KV -l $LOCATION --enable-rbac-authorization true --retention-days 7
KV_ID=$(az keyvault show -g $RG -n $KV --query id -o tsv)
az role assignment create --assignee-object-id $(az ad signed-in-user show --query id -o tsv) \
  --assignee-principal-type User --role "Key Vault Secrets Officer" --scope $KV_ID
az role assignment create --assignee-object-id $UAMI_PRINCIPAL_ID --assignee-principal-type ServicePrincipal \
  --role "Key Vault Secrets User" --scope $KV_ID
```

</details>

---

⬅️ 이전: [2. PostgreSQL Private Endpoint 구성](../2.%20PostgreSQL%20Private%20Endpoint%20구성/README.md) | ➡️ 다음: [4. Container Apps 배포](../4.%20Container%20Apps%20배포/README.md)
