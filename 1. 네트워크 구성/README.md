# 1. 네트워크 구성

> ⏱ 10분 | 리소스 그룹을 만들고, VNet 1개와 용도별 서브넷 3개를 만듭니다.

| 서브넷 | 주소 | 용도 |
| --- | --- | --- |
| `snet-agw` | `10.10.1.0/24` | Application Gateway 전용 |
| `snet-aca` | `10.10.2.0/23` | Container Apps 환경 (`Microsoft.App/environments` 위임) |
| `snet-pe` | `10.10.10.0/24` | Private Endpoint (PostgreSQL, Key Vault, Container Apps 환경) |

## 1-1. 리소스 그룹 만들기

> ℹ️ 강사가 리소스 그룹을 미리 만들어 둔 경우(참가자에게 구독 권한이 없는 경우) 이 단계는 건너뜁니다.

1. 상단 검색창에서 `리소스 그룹` → `+ 만들기`를 클릭합니다.
2. `기본` 탭을 아래와 같이 설정합니다.
   - 구독: 할당받은 구독
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 지역: `(Asia Pacific) Korea Central`

3. `검토 + 만들기` → **유효성 검사를 통과했습니다**를 확인하고 `만들기`를 클릭합니다.

> 🗣️ **AWS 비교**: 리소스 그룹은 CloudFormation 스택처럼 관련 리소스를 묶는 **수명 주기 단위**입니다. 실습이 끝나면 리소스 그룹 하나만 삭제하면 안의 리소스가 모두 정리됩니다. 리소스 그룹의 지역은 메타데이터 저장 위치일 뿐이고, 안의 리소스는 다른 지역에 둘 수 있습니다(예: 모듈 7의 Load Testing은 Japan East).

## 1-2. 가상 네트워크 기본 사항

1. 상단 검색창에서 `가상 네트워크` → `만들기`를 클릭합니다.
2. `기본` 탭을 아래와 같이 설정합니다.
   - 구독: 할당받은 구독
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 가상 네트워크 이름: `vnet-hfn-userXX`
   - 지역: `(Asia Pacific) Korea Central`

   ![VNet 기본](images/01-01-vnet-basics.png)

3. `보안` 탭은 그대로 두고 `주소 공간` 탭으로 이동합니다.

## 1-3. 주소 공간과 서브넷

1. 주소 공간 시작 주소를 `10.10.0.0`(크기 `/16`)으로 바꿉니다.
2. 기본으로 들어 있는 `default` 서브넷 오른쪽의 `서브넷 삭제`(휴지통)를 클릭합니다.
3. `+ 서브넷 추가`를 클릭하고 아래 표대로 서브넷 3개를 하나씩 추가합니다.

| 이름 | 시작 주소 | 크기 | 서브넷 위임 |
| --- | --- | --- | --- |
| `snet-agw` | `10.10.1.0` | `/24` | 없음 |
| `snet-aca` | `10.10.2.0` | **`/23`** | **`Microsoft.App/environments`** |
| `snet-pe` | `10.10.10.0` | `/24` | 없음 |

`snet-aca`를 추가할 때는 크기를 `/23`으로 바꾸고, 아래쪽 `서브넷 위임`에서 `Microsoft.App/environments`를 선택합니다.

![snet-aca 위임](images/01-02-subnet-aca-delegation.png)

4. 서브넷 3개가 모두 보이는지 확인합니다.

   ![서브넷 목록](images/01-03-subnets.png)

> ℹ️ 다른 VNet과 주소가 겹친다는 경고가 보일 수 있습니다. 실습에서는 VNet Peering을 하지 않으므로 무시해도 됩니다.

## 1-4. 검토 + 만들기

1. `검토 + 만들기` → **유효성 검사 통과**를 확인하고 `만들기`를 클릭합니다.

   ![검토](images/01-04-vnet-review.png)

2. 배포가 끝나면 `리소스로 이동` → `설정` > `서브넷`에서 결과를 확인합니다.

   ![생성된 서브넷](images/01-05-vnet-subnets-created.png)

✅ 확인 포인트

- **AGW v2는 전용 서브넷이 필요합니다.** 다른 리소스를 같은 서브넷에 둘 수 없습니다. AGW를 VNet 안에 배포하는 것이 "VNet Injection"입니다.
- **Workload profiles 형식의 Container Apps 환경은 위임된 서브넷이 필요합니다**(최소 `/27`, 실습은 `/23`).
- **새 VNet의 서브넷은 기본적으로 Private 서브넷**(`기본 아웃바운드 액세스 사용 안 함`)입니다. 위임된 서브넷(Container Apps)과 공용 IP가 있는 Application Gateway는 각 서비스가 아웃바운드를 관리하므로 그대로 두어도 됩니다.
- **AWS 비교**: Azure 서브넷은 AZ에 묶이지 않고 리전 전체에 걸칩니다. AWS처럼 AZ마다 서브넷을 만들 필요가 없습니다.

<details>
<summary>⌨️ CLI 따라잡기</summary>

```bash
source ~/hfn-lab.env
az group create -n $RG -l $LOCATION
az network vnet create -g $RG -n $VNET -l $LOCATION \
  --address-prefixes 10.10.0.0/16 \
  --subnet-name snet-agw --subnet-prefixes 10.10.1.0/24
az network vnet subnet create -g $RG --vnet-name $VNET -n snet-aca \
  --address-prefixes 10.10.2.0/23 --delegations Microsoft.App/environments
az network vnet subnet create -g $RG --vnet-name $VNET -n snet-pe \
  --address-prefixes 10.10.10.0/24
```

</details>

---

⬅️ 이전: [0. 사전 준비](../0.%20사전%20준비/README.md) | ➡️ 다음: [2. PostgreSQL Private Endpoint 구성](../2.%20PostgreSQL%20Private%20Endpoint%20구성/README.md)
