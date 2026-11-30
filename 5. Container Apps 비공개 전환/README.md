# 5. Container Apps 비공개 전환 (환경 Private Endpoint)

> ⏱ 10분 | 퍼블릭 엔드포인트로 동작을 확인했으니, 인터넷에서 앱으로 바로 들어오는 경로를 막고 VNet 안의 **Private Endpoint로만** 접근하게 바꿉니다. 다음 모듈의 AGW가 이 Private Endpoint를 거쳐 앱에 연결됩니다.

| 만드는 것 | 이름 | AWS 비교 |
| --- | --- | --- |
| Container Apps 환경 Private Endpoint | `pe-cae-hfn-userXX` | VPC Endpoint Service (PrivateLink) |
| 프라이빗 DNS 영역 | `privatelink.koreacentral.azurecontainerapps.io` | Route 53 Private Hosted Zone |

```mermaid
flowchart LR
    U[인터넷 사용자] -- "❌ 403 차단" --> CAE
    subgraph VNet["vnet-hfn-userXX"]
        PE["pe-cae-hfn-userXX<br/>10.10.10.x (snet-pe)"] --> CAE["cae-hfn-userXX<br/>ca-signage-hub"]
        CAE --> PEPG["PostgreSQL PE<br/>10.10.10.5"]
    end
```

## 5-1. 공용 네트워크 액세스 사용 안 함

1. `cae-hfn-userXX`(Container Apps 환경) → 왼쪽 `설정` > `네트워킹` → `일반` 탭으로 이동합니다.
2. 공용 네트워크 액세스를 **사용 안 함**으로 바꾸고 `적용`을 클릭합니다(약 1분).

   ![공용 네트워크 액세스 사용 안 함](images/05-01-aca-public-disabled.png)

> ℹ️ `가상 네트워크` 섹션(VNet, 서브넷, 가상 IP `외부`)은 만든 뒤 바꿀 수 없습니다. 바꾸는 것은 **인바운드 공개 여부**뿐이고, 앱과 DB 연결(아웃바운드)은 그대로입니다.

## 5-2. Container Apps 환경 Private Endpoint 생성

1. 상단 검색창에서 `프라이빗 엔드포인트` → `만들기`를 클릭합니다.
2. `기본 사항` 탭
   - 리소스 그룹: **`rg-hfn-lab-userXX`**
   - 이름: `pe-cae-hfn-userXX` (네트워크 인터페이스 이름은 자동 입력)
   - 지역: `Korea Central`

   ![PE 기본 사항](images/05-02-pe-aca-basics.png)

   > ⚠️ **리허설 이슈**: 리소스 그룹에 `rg-hfn-lab-userXX`를 입력하면 `ME_cae-hfn-userXX_rg-hfn-lab-userXX_koreacentral`도 함께 검색되고 **이 항목이 먼저 선택**됩니다. 이 그룹은 Container Apps 환경이 자동으로 만든 인프라용 관리 리소스 그룹이므로 쓰면 안 됩니다. 목록에서 `rg-hfn-lab-userXX`를 정확히 골랐는지 확인합니다.

3. `리소스` 탭
   - 연결 방법: `내 디렉터리에서 Azure 리소스에 연결합니다.`
   - 리소스 종류: `Microsoft.App/managedEnvironments`
   - 리소스: `cae-hfn-userXX` / 대상 하위 리소스: `managedEnvironments`

   ![PE 리소스](images/05-03-pe-aca-resource.png)

4. `가상 네트워크` 탭: 가상 네트워크 `vnet-hfn-userXX`, 서브넷 **`snet-pe`**, 프라이빗 IP `동적으로 IP 주소 할당`

   ![PE 가상 네트워크](images/05-04-pe-aca-vnet.png)

5. `DNS` 탭: 프라이빗 DNS 영역과 통합 **예** → 리소스 그룹 `rg-hfn-lab-userXX`, `(신규) privatelink.koreacentral.azurecontainerapps.io`

   ![PE DNS](images/05-05-pe-aca-dns.png)

6. `검토 + 만들기`에서 설정을 확인하고 `만들기`를 클릭합니다. ⏳ 약 2~3분 걸립니다.

   ![PE 검토](images/05-06-pe-aca-review.png)

## 5-3. 사설 DNS와 차단 확인

1. `pe-cae-hfn-userXX` → `설정` > `DNS 구성`
   - ✅ 네트워크 인터페이스 IP `10.10.10.x` (리허설: `10.10.10.6`)
   - ✅ FQDN `*.<환경 고유 이름>.koreacentral.azurecontainerapps.io`
   - ✅ 구성 이름 `privatelink-koreacentral-azurecontainerapps-io` → `<환경 고유 이름>.privatelink...` = `10.10.10.x`

   ![PE DNS 구성](images/05-07-pe-aca-dns-config.png)

2. 노트북 브라우저에서 앱 URL을 새로고침합니다.
   - ✅ 아래 메시지(HTTP 403)가 나오면 정상(차단)입니다.

   ![퍼블릭 접속 차단](images/05-08-aca-public-blocked.png)

3. Cloud Shell에서도 확인합니다.

```bash
source ~/hfn-lab.env
curl -s -o /dev/null -w "%{http_code}\n" https://$APP_FQDN/healthz   # 403 = 정상(차단)
az network private-dns record-set a list -g $RG \
  -z privatelink.${LOCATION}.azurecontainerapps.io \
  --query "[].{name:name,ip:aRecords[0].ipv4Address}" -o table
```

리허설 결과:

```text
403
Name                Ip
------------------  ----------
politebay-42ce308d  10.10.10.6
```

> 🗣️ **설명**
> - Container Apps 환경 Private Endpoint는 **환경 단위**로 붙습니다. 앱 FQDN(`ca-signage-hub.politebay-xxxx...`)은 공용 DNS에서 `politebay-xxxx.privatelink.koreacentral.azurecontainerapps.io`로 CNAME 되고, VNet에 연결된 프라이빗 DNS 영역이 이 이름을 **사설 IP**로 돌려줍니다. 환경 안의 모든 앱이 같은 IP를 쓰고 **Host 헤더**로 앱을 구분합니다.
> - 인터넷에서 보면 CNAME 끝이 공인 IP지만, 환경이 공용 액세스를 거부하므로 403이 반환됩니다.
> - AWS 비교: 공개 ALB를 없애고 VPC Endpoint Service(PrivateLink)로만 서비스를 노출하는 구성과 비슷합니다.

✅ 이제 인터넷에서 앱으로 직접 들어오는 길은 막혔습니다. 다음 모듈에서 **AGW WAF v2를 유일한 공개 진입점**으로 만듭니다.

<details>
<summary>⌨️ CLI 따라잡기</summary>

```bash
source ~/hfn-lab.env
az containerapp env update -g $RG -n $ACA_ENV --public-network-access Disabled
ACA_ENV_ID=$(az containerapp env show -g $RG -n $ACA_ENV --query id -o tsv)

az network private-endpoint create -g $RG -n pe-cae-hfn-$USER_ID -l $LOCATION \
  --vnet-name $VNET --subnet snet-pe \
  --private-connection-resource-id $ACA_ENV_ID --group-id managedEnvironments \
  --connection-name pec-cae-hfn-$USER_ID

ACA_PDNS="privatelink.${LOCATION}.azurecontainerapps.io"
az network private-dns zone create -g $RG -n $ACA_PDNS
az network private-dns link vnet create -g $RG -n link-aca -z $ACA_PDNS -v $VNET -e false
az network private-endpoint dns-zone-group create -g $RG \
  --endpoint-name pe-cae-hfn-$USER_ID -n default \
  --private-dns-zone $ACA_PDNS --zone-name containerapps

curl -s -o /dev/null -w "%{http_code}\n" https://$APP_FQDN/healthz
```

</details>

---

⬅️ 이전: [4. Container Apps 배포](../4.%20Container%20Apps%20배포/README.md) | ➡️ 다음: [6. Application Gateway WAF v2 구성](../6.%20Application%20Gateway%20WAF%20v2%20구성/README.md)
