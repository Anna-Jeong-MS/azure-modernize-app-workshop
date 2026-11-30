# 2. Azure Database for PostgreSQL + Private Endpoint

> ⏱ 20분 | 공용 접근 없이 Private Endpoint로만 접속되는 PostgreSQL 유연한 서버 만들기

## 2-1. 기본 사항

1. 상단 검색창에서 `Azure Database for PostgreSQL 유연한 서버` → `만들기`를 클릭합니다.
2. `기본` 탭을 아래와 같이 설정합니다.
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 서버 이름: `pg-hfn-userXX-<suffix>` (Cloud Shell에서 `echo $PG`)
   - 지역: `Korea Central`
   - PostgreSQL 버전: `16`
   - 워크로드 유형: **개발/테스트** → 컴퓨팅 + 스토리지가 **버스트 가능(Burstable)** 으로 바뀝니다
   - 중요 비즈니스용(고가용성) > 영역 복원력: **사용 안 함(99.9% SLA)**

   ![PG 기본](images/02-02-pg-basics.png)

3. 아래로 내려 인증을 설정합니다.
   - 인증 방법: **PostgreSQL 인증만**
   - 관리자 로그인: `hfnadmin`
   - 암호 / 암호 확인: 모듈 0에서 정한 암호(`$PG_PASSWORD`와 같은 값)

   ![PG 인증](images/02-03-pg-basics-auth.png)

> ⚠️ **리허설 이슈 – `SkuNotAvailable`**: 리허설 당시 Korea Central에서 `Standard_B1ms`와 `Standard_B2s`가 용량 부족으로 배포에 실패했습니다. 같은 오류가 나면 `서버 구성` 링크에서 컴퓨팅 크기를 **`Standard_B2ats_v2`** 로 바꿔서 다시 만듭니다. (실패한 서버 이름은 삭제가 끝날 때까지 몇 분 동안 다시 쓸 수 없습니다.)

## 2-2. 네트워킹 – 공용 액세스 끄고 Private Endpoint 추가

1. `다음: 네트워킹 >`을 클릭합니다.
2. 아래와 같이 설정합니다.
   - 연결 방법: **공용 액세스(허용된 IP 주소) 및 프라이빗 엔드포인트**
   - **`공용 IP 주소를 사용하여 인터넷을 통해 이 리소스에 공용 액세스 허용` 체크 해제** → 방화벽 규칙이 비활성화됩니다

   ![PG 네트워킹](images/02-04-pg-networking.png)

3. `프라이빗 엔드포인트` 섹션에서 `+ 프라이빗 엔드포인트 만들기`를 클릭하고 아래와 같이 입력한 뒤 `확인`을 클릭합니다.
   - 이름: `pe-pg-hfn-userXX`
   - 대상 하위 리소스: `postgresqlServer`
   - 가상 네트워크: `vnet-hfn-userXX` / 서브넷: **`snet-pe`**
   - 프라이빗 DNS 영역과 통합: **예** → `privatelink.postgres.database.azure.com`

   ![PE 추가](images/02-05-pg-add-pe.png)

> ⚠️ 확인을 누른 뒤 목록(그리드)의 서브넷 열이 `snet-agw`처럼 다르게 보이는 Portal 표시 버그가 있었습니다. 다음 단계 `검토 + 만들기` 화면에서 서브넷이 `snet-pe`인지 꼭 확인합니다.

## 2-3. 검토 + 만들기

1. `검토 + 만들기` 탭에서 네트워킹 항목을 확인합니다.
   - 공용 액세스 허용: **아니요**
   - 서브넷: **snet-pe**, 프라이빗 DNS 영역과 통합: **예**

   ![검토](images/02-06-pg-review.png)

2. `만들기`를 클릭합니다. ⏳ 약 5~10분 걸립니다.

   ![배포 중](images/02-07-pg-deploying.png)

> 🗣️ **배포 대기 중 설명**: Private Endpoint는 `snet-pe` 안에 NIC(사설 IP)를 만들어 PaaS에 연결합니다. 앱은 원래 FQDN(`*.postgres.database.azure.com`)을 그대로 쓰고, VNet에 연결된 Private DNS Zone이 이를 **사설 IP**로 확인해 줍니다. (AWS 비교: Interface VPC Endpoint + Route 53 Private Hosted Zone)
>
> 💡 빠른 참가자는 기다리는 동안 [모듈 3-1(Container Registry 생성)](../3.%20ACR%20이미지%20업로드%20및%20Key%20Vault%20구성/README.md)을 먼저 시작해도 됩니다.

## 2-4. 데이터베이스 생성

1. 배포가 끝나면 `리소스로 이동` → `설정` > `데이터베이스` → `+ 추가`를 클릭합니다.
2. 이름 `signagedb`를 입력하고 `저장`합니다.

   ![데이터베이스](images/02-09-pg-databases.png)

## 2-5. 결과 확인

1. `설정` > `네트워킹`에서 확인합니다.
   - 공용 액세스: **체크 해제**
   - 프라이빗 엔드포인트 `pe-pg-hfn-userXX`: **Approved**

   ![PG 네트워킹 결과](images/02-08-pg-networking-after.png)

2. 리소스 그룹에서 `pe-pg-hfn-userXX`를 열어 서브넷이 `snet-pe`, 연결 상태가 `승인됨`인지 확인합니다.

   ![PE 개요](images/02-10-pe-pg-overview.png)

3. 리소스 그룹에서 프라이빗 DNS 영역 `privatelink.postgres.database.azure.com` → `DNS 관리` > `가상 네트워크 링크`를 열어 **`vnet-hfn-userXX`가 연결(상태: 완료됨)** 되어 있는지 확인합니다.
   - 목록이 비어 있으면 `+ 추가` → 링크 이름 `link-vnet-hfn-userXX`, 가상 네트워크 `vnet-hfn-userXX`, 자동 등록 사용 **체크 안 함** → `만들기`

4. Cloud Shell(VNet 밖)에서 접속이 **안 되는지** 확인합니다.

```bash
source ~/hfn-lab.env
nslookup $PG.postgres.database.azure.com
az network private-dns record-set a list -g $RG -z privatelink.postgres.database.azure.com \
  --query "[].{name:name,ip:aRecords[0].ipv4Address}" -o table
timeout 5 bash -c "</dev/tcp/$PG.postgres.database.azure.com/5432" && echo "열림" || echo "접속 불가(정상)"
```

리허설 결과:

```text
# 공용 DNS: privatelink CNAME만 있고 공용 A 레코드는 없음
pg-hfn-user00-8f38d.postgres.database.azure.com  CNAME  pg-hfn-user00-8f38d.privatelink.postgres.database.azure.com

# Private DNS Zone (VNet 안에서만 사용)
Name                 Ip
-------------------  ----------
pg-hfn-user00-8f38d  10.10.10.5

접속 불가(정상)
```

<details>
<summary>⌨️ CLI 따라잡기</summary>

```bash
source ~/hfn-lab.env
az postgres flexible-server create -g $RG -n $PG -l $LOCATION \
  --version 16 --tier Burstable --sku-name Standard_B2ats_v2 --storage-size 32 \
  --admin-user $PG_ADMIN --admin-password "$PG_PASSWORD" \
  --public-access Disabled --yes
az postgres flexible-server db create -g $RG -s $PG -n $PG_DB

PG_ID=$(az postgres flexible-server show -g $RG -n $PG --query id -o tsv)
az network private-endpoint create -g $RG -n pe-pg-hfn-$USER_ID -l $LOCATION \
  --vnet-name $VNET --subnet snet-pe \
  --private-connection-resource-id $PG_ID --group-id postgresqlServer \
  --connection-name pec-pg-hfn-$USER_ID
az network private-dns zone create -g $RG -n privatelink.postgres.database.azure.com
az network private-dns link vnet create -g $RG -n link-$VNET \
  --zone-name privatelink.postgres.database.azure.com \
  --virtual-network $VNET --registration-enabled false
az network private-endpoint dns-zone-group create -g $RG \
  --endpoint-name pe-pg-hfn-$USER_ID -n default \
  --private-dns-zone privatelink.postgres.database.azure.com --zone-name postgres
```

</details>

---

⬅️ 이전: [1. 네트워크 구성](../1.%20네트워크%20구성/README.md) | ➡️ 다음: [3. ACR 이미지 업로드 및 Key Vault 구성](../3.%20ACR%20이미지%20업로드%20및%20Key%20Vault%20구성/README.md)
