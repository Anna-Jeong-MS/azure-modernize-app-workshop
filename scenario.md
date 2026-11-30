# 현대퓨처넷 Azure Hands-on Lab 시나리오

## AGW WAF v2 (VNet Injection) + Azure Container Apps Auto Scale + Azure Database for PostgreSQL Private Endpoint

> 이 문서는 실습 진행용 **마스터 시나리오(강사용)** 입니다.
> 리허설을 마치고 실제 Portal 캡처와 함께 모듈별 폴더(`N. 모듈명/README.md` + `images/`)로 나눴습니다. **참가자 진행 순서와 화면은 각 모듈 README가 기준**입니다.

> ✅ **리허설 반영 사항 (요약)**
> - PostgreSQL: `B1ms`/`B2s`가 Korea Central에서 `SkuNotAvailable` → **`Standard_B2ats_v2`**. `max_connections`를 **50**으로 올림(기본 25 중 15개 예약)
> - Key Vault: 정책이 공용 액세스를 강제로 끔 → **Key Vault Private Endpoint** 추가, 비밀은 ARM(`az rest`)으로 저장
> - Container Apps 마법사: 레지스트리 인증은 `시스템 할당 ID (환경)`만 선택 가능 → UAMI는 Key Vault 참조용으로 배포 후 추가
> - AGW: 거버넌스가 `snet-agw`에 NSG 자동 연결 → `GatewayManager` 65200-65535 + `Internet` 80/443 허용 필요. 마법사 프로브 `/` → `/healthz`로 변경. WAF 정책은 **검색 모드로 생성** → 개요에서 `방지 모드로 전환`. 관리형 규칙 기본값 **DRS 2.2**
> - 진단 설정 대상 테이블 `리소스별` → KQL은 `AGWFirewallLogs` / `AGWAccessLogs`
> - 앱: 복제본당 DB 연결 풀 크기 환경 변수 **`PG_POOL_MAX_SIZE`(기본 3)** 추가
> - Azure Load Testing: Korea Central 미지원 → **Japan East**
> - 리허설 구독은 야간에 PostgreSQL·AGW를 자동 중지 → 실습 전 상태 확인

---

## 1. 워크숍 개요

| 항목 | 내용 |
| --- | --- |
| 고객 | 현대퓨처넷 |
| 대상 | AWS 경험이 있는 인프라·클라우드·개발 엔지니어 |
| 전체 일정 | 오후 반일: 이론 2시간 + 실습 3시간 |
| 이론 | Azure for AWS Professionals (2시간) – 다중 Account 대응(Entra ID / 관리 그룹 / 구독) 포함 |
| 실습 | AGW WAF v2 (VNet Injection) + Container Apps Auto Scale + PostgreSQL Private Endpoint (3시간) |
| 실습 환경 | Microsoft에서 Azure 구독과 실습 계정을 준비하고, 참가자는 개인 노트북을 가져옵니다 |
| 실습 도구 | 웹 브라우저(Azure Portal, Azure Cloud Shell) – 로컬 설치 필요 없음 |

### 🎯 실습 목표

실습을 마치면 참가자는 다음을 직접 구성하고 검증할 수 있습니다.

- VNet과 용도별 서브넷 설계(AGW 전용 서브넷, Container Apps 위임 서브넷, Private Endpoint 서브넷)
- **Azure Database for PostgreSQL 유연한 서버**를 **Private Endpoint**로만 접근하도록 구성(Public 접근 차단)
- 데모 앱 이미지를 **Azure Container Registry(ACR)** 에 빌드·업로드하고 **Managed Identity**로 Pull
- DB 암호를 **Key Vault**에 저장하고 Container Apps에서 **Key Vault 참조**로 사용
- **Container Apps 환경을 VNet에 통합**해서 데모 앱을 배포하고, **퍼블릭 엔드포인트로 먼저 동작 확인**
- 확인이 끝나면 Container Apps 환경의 **퍼블릭 접근을 끄고 Private Endpoint로 전환**
- **Application Gateway WAF v2**를 VNet에 배포하고, 인터넷 → AGW → Private Endpoint → Container Apps로 이어지는 단일 진입점 구성
- **HTTP 동시 요청 기반 Auto Scale** 규칙을 구성하고 **Azure Load Testing**으로 Scale-out 확인
- **WAF 정책(OWASP DRS + Custom Rule)** 으로 SQL Injection, XSS, 악성 봇 차단을 확인하고 Log Analytics에서 로그 분석

---

## 2. 비즈니스 시나리오 & 데모 앱

### 2.1 시나리오 배경

> ⚠️ 고객 사업 내용은 사전 미팅에서 다시 확인하고 용어를 맞춥니다.

현대퓨처넷은 **엘리베이터 TV, 옥외 미디어 등 디지털 사이니지 광고 플랫폼**과 **그룹사 IT 서비스**를 운영합니다.
실습에서는 다음 가상 시나리오를 사용합니다.

> **"전국 오피스 빌딩·아파트 엘리베이터와 옥외 사이니지 단말 수천 대가 광고 편성표(Playlist)를 받아가고, 광고를 재생할 때마다 노출(Impression) 로그를 전송한다. 광고주는 웹 포털에서 캠페인 성과를 조회한다."**

| 비즈니스 요구사항 | 기술 과제 | 실습 구성 요소 |
| --- | --- | --- |
| 출근(07~09시), 점심, 퇴근 시간대에 단말 요청이 몰림 | 트래픽 버스트에 맞춘 탄력적 확장, 유휴 시간 비용 절감 | **Container Apps HTTP Scale Rule** (min 1 ~ max 10) |
| 광고주 포털이 인터넷에 공개되어 공격 대상이 됨 | OWASP Top 10 공격·악성 봇 차단, 단일 진입점 | **Application Gateway WAF v2** + WAF Policy |
| 광고주·정산·노출 데이터는 민감 정보 | DB에 공용 접근 금지, 사설망으로만 접근 | **PostgreSQL 유연한 서버 + Private Endpoint** + Private DNS |
| DB 암호·배포 이미지를 안전하게 관리 | 코드·설정에 비밀 정보를 넣지 않고, 승인된 레지스트리 이미지만 배포 | **Key Vault + ACR + Managed Identity** |
| 운영팀이 장애·보안 이벤트를 빠르게 확인 | 중앙 로그 수집, 쿼리 기반 분석 | **Log Analytics** (WAF 로그, Container Apps 로그) |
| AWS에서 쓰던 운영 모델을 Azure로 옮김 | 서비스 매핑, 계정·권한 구조 이해 | 이론 세션 연계(아래 2.4) |

### 2.2 데모 앱: **HFN Signage Hub** (디지털 사이니지 광고 송출·노출 관리)

단일 컨테이너(웹 UI + REST API)로 구성해서 3시간 안에 배포와 검증을 모두 마칠 수 있게 합니다.

**화면 (Web UI)**

| 화면 | 설명 | 실습 활용 |
| --- | --- | --- |
| 대시보드 `/` | 오늘 노출 수, 진행 중인 캠페인, 온라인 단말 수, 시간대별 노출 차트 | 앱 동작, DB 연동 확인 |
| 캠페인 검색 `/campaigns?search=` | 광고주·캠페인명 검색 | **WAF SQLi/XSS 테스트 대상** |
| 단말 현황 `/screens` | 빌딩·지역별 사이니지 단말 목록과 상태 | DB 조회 확인 |
| 화면 하단 상태 바 | `Served by: <replica 이름>` / `Client IP (X-Forwarded-For)` / `DB host → 확인된 IP` | **Scale-out 분산**, **AGW 경유**, **Private Endpoint IP 확인** |

**API**

| Method | Path | 설명 | 실습 활용 |
| --- | --- | --- | --- |
| GET | `/healthz` | DB와 상관없이 앱 프로세스 상태만 확인 | **AGW Health Probe** |
| GET | `/readyz` | DB 연결까지 확인 | 배포 검증 |
| GET | `/api/info` | 버전, replica hostname, `PGHOST`가 가리키는 IP(DNS 조회 결과), DB 연결 상태 | **PE 사설 IP(10.10.10.x) 확인** |
| GET | `/api/campaigns?search=` | 캠페인 검색(파라미터 바인딩 사용) | WAF 테스트 |
| POST | `/api/campaigns` | 캠페인 등록 | 쓰기 확인 |
| GET | `/api/screens` | 단말 목록 | |
| GET | `/api/playlist?screen=SCR-0001` | 단말이 편성표를 요청하면 노출 로그 1건을 INSERT하고 편성표를 반환합니다(`SIMULATED_LATENCY_MS`로 처리 지연 흉내) | **부하 테스트 대상 (Auto Scale)** |
| GET | `/api/stats/hourly` | 시간대별 노출 집계 | 대시보드 차트 |

**데이터 모델 (PostgreSQL `signagedb`)** – 앱이 시작할 때 테이블을 만들고 샘플 데이터를 넣습니다.

```text
screens     (screen_id PK 'SCR-0001', site_name '강남 A오피스타워', location_type ELEVATOR|OUTDOOR|STORE, region, status)
campaigns   (id PK, advertiser, title, category, start_date, end_date, budget_krw, status)
impressions (id BIGSERIAL PK, screen_id FK, campaign_id FK, played_at TIMESTAMPTZ, duration_sec)
```

- 샘플 데이터: 단말 20대(서울·판교·부산 등 오피스·아파트·옥외), 캠페인 8개(가상 광고주)

**기술 스택 / 실행 정보**

| 항목 | 값 |
| --- | --- |
| 런타임 | Python 3.12, FastAPI, Uvicorn, psycopg 3, Jinja2 |
| 포트 | `8000` |
| 소스 코드 | 이 리포지토리의 `app/` 폴더 (Dockerfile 포함) |
| 컨테이너 이미지 | 참가자가 본인 ACR에 빌드: `acrhfnuserXX<suffix>.azurecr.io/hfn-signage-hub:1.0` |
| 환경 변수 | `PGHOST`, `PGPORT=5432`, `PGDATABASE=signagedb`, `PGUSER`, `PGPASSWORD`(Key Vault 참조 secret), `PGSSLMODE=require`, `SIMULATED_LATENCY_MS=100`, `PG_POOL_MAX_SIZE=3`, `APP_VERSION` |

### 2.3 목표 아키텍처

```mermaid
flowchart LR
    client["광고주 포털 사용자<br/>사이니지 단말"] -->|HTTP 80| pip["Public IP"]
    alt["Azure Load Testing"] -.->|부하 생성| pip

    subgraph RG["rg-hfn-lab-userXX"]
        subgraph VNET["vnet-hfn-userXX 10.10.0.0/16"]
            subgraph S1["snet-agw 10.10.1.0/24"]
                agw["Application Gateway WAF v2<br/>Autoscale 1-3<br/>WAF Policy: DRS + Custom Rule"]
            end
            subgraph S2["snet-aca 10.10.2.0/23<br/>Microsoft.App/environments 위임"]
                env["Container Apps Environment<br/>Workload profiles, VNet 통합<br/>Public network access Disabled"]
                app["ca-signage-hub<br/>replica 1-10<br/>HTTP Scale Rule"]
            end
            subgraph S3["snet-pe 10.10.10.0/24"]
                peAca["Private Endpoint<br/>Container Apps 환경"]
                pePg["Private Endpoint<br/>PostgreSQL"]
            end
        end
        pg[("PostgreSQL 유연한 서버<br/>Public access Disabled")]
        acr["Azure Container Registry<br/>hfn-signage-hub:1.0"]
        kv["Key Vault<br/>secret: pg-password"]
        mi["User-assigned<br/>Managed Identity"]
        dns["Private DNS Zones<br/>privatelink.postgres.database.azure.com<br/>privatelink.koreacentral.azurecontainerapps.io"]
        law["Log Analytics"]
    end

    pip --> agw
    agw -->|"HTTPS 443, Host: 앱 FQDN"| peAca --> app
    app -->|"TCP 5432, TLS"| pePg --> pg
    app -.->|ID 사용| mi
    mi -.->|AcrPull| acr
    mi -.->|Key Vault Secrets User| kv
    agw -.->|FQDN 확인| dns
    agw -.->|WAF/Access Log| law
    env -.->|Console/System Log| law
```

> 📸 **[CAPTURE 00-01]** draw.io로 그린 최종 아키텍처 이미지 → `images/00-01-architecture.png`

**트래픽 흐름**

1. 사용자/단말 → `http://<AGW Public IP>` (WAF Policy가 L7 검사)
2. AGW → Container App FQDN으로 HTTPS 443 요청. VNet에 연결된 Private DNS(`privatelink.koreacentral.azurecontainerapps.io`)가 이 FQDN을 **Container Apps 환경 Private Endpoint IP(10.10.10.x)** 로 확인합니다.
3. Container App → `pg-xxx.postgres.database.azure.com:5432`. Private DNS가 CNAME(`privatelink`)을 따라가 **PostgreSQL Private Endpoint IP(10.10.10.x)** 로 확인합니다.
4. Container App은 시작할 때 Managed Identity로 ACR에서 이미지를 Pull하고, Key Vault에서 `pg-password`를 읽어 환경 변수 `PGPASSWORD`로 주입합니다.
5. 인터넷에서 Container App 또는 PostgreSQL로 직접 접근하면 **실패**합니다(검증 단계에서 확인).

**구성 순서** – 처음부터 막지 않고, 동작을 먼저 확인한 뒤 단계적으로 잠급니다.

```mermaid
flowchart LR
    a["모듈 3<br/>ACR 이미지 빌드<br/>Key Vault 암호 저장"] --> b["모듈 4<br/>Container Apps 배포<br/>퍼블릭 URL로 동작 확인"]
    b --> c["모듈 5<br/>퍼블릭 접근 차단<br/>환경 Private Endpoint"]
    c --> d["모듈 6<br/>AGW WAF v2 연결<br/>AGW 경유로만 접근"]
```

### 2.4 이론 세션 연계 – AWS ↔ Azure 매핑

| AWS | Azure | 실습에서 확인하는 것 |
| --- | --- | --- |
| AWS Organizations / OU | Microsoft Entra 테넌트 / 관리 그룹 | 모듈 0: 테넌트·구독 확인 |
| AWS Account | 구독 (Subscription) | 모듈 0: 구독 범위 |
| IAM Identity Center / IAM Role | Entra ID 사용자·그룹 + Azure RBAC | 모듈 0: 리소스 그룹 범위 역할 확인 |
| CloudFormation Stack / 태그 묶음 | 리소스 그룹 (+ Bicep/ARM) | 실습 리소스 전체를 RG 하나로 관리하고 일괄 삭제 |
| VPC / Subnet / Security Group | VNet / Subnet / NSG | 모듈 1 |
| ECR + CodeBuild | Azure Container Registry + ACR Tasks(`az acr build`) | 모듈 3 |
| Secrets Manager | Key Vault | 모듈 3, 4 |
| ECS Task IAM Role | Managed Identity + Azure RBAC | 모듈 3, 4 |
| ECS on Fargate / App Runner | Azure Container Apps | 모듈 4, 5, 7 |
| ALB + AWS WAF | Application Gateway WAF v2 + WAF Policy | 모듈 6, 8 |
| ECS Service Auto Scaling | Container Apps Scale Rule (KEDA 기반) | 모듈 7 |
| RDS for PostgreSQL | Azure Database for PostgreSQL 유연한 서버 | 모듈 2 |
| VPC Interface Endpoint (PrivateLink) | Private Endpoint (Private Link) | 모듈 2, 5 |
| Route 53 Private Hosted Zone | Azure Private DNS Zone | 모듈 2, 5 |
| CloudWatch Logs / Logs Insights | Log Analytics / KQL | 모듈 8 |
| Distributed Load Testing on AWS | Azure Load Testing | 모듈 7 |

---

## 3. 타임테이블 (실습 3시간)

| 시간 | 모듈 | 내용 | 배포 대기 시간 활용 |
| --- | --- | --- | --- |
| T+0:00 – 0:15 | 0. 사전 준비 | 로그인, 구독·RBAC 확인, Cloud Shell, 변수 설정, 소스 코드 가져오기 | |
| T+0:15 – 0:25 | 1. 네트워크 구성 | VNet과 서브넷 3개 | |
| T+0:25 – 0:45 | 2. PostgreSQL + Private Endpoint | 유연한 서버 + PE + Private DNS, Public 접근 차단 | 배포(약 5~10분) 중에 PE/DNS 동작 원리 설명 |
| T+0:45 – 1:05 | 3. ACR + Key Vault + Managed Identity | 이미지 빌드·업로드, ID 생성, 권한 부여, DB 암호 저장 | ACR 빌드(약 2~3분) 중에 Managed Identity·RBAC 설명 |
| T+1:05 – 1:25 | 4. Container Apps 배포 (퍼블릭) | VNet 통합 환경, ACR 이미지, Key Vault 참조, 퍼블릭 URL로 동작 확인 | 환경 생성(약 5~10분) 중에 Container Apps 구조 설명 |
| T+1:25 – 1:35 | ☕ 휴식 | | |
| T+1:35 – 1:45 | 5. Container Apps 비공개 전환 | 퍼블릭 접근 차단, 환경 Private Endpoint + Private DNS | |
| T+1:45 – 2:15 | 6. Application Gateway WAF v2 | WAF Policy, AGW, Backend 설정, Probe, 진단 로그 | AGW 배포(약 5~10분) 중에 Azure Load Testing 리소스 미리 생성 |
| T+2:15 – 2:35 | 7. Auto Scale + 부하 테스트 | Scale Rule, Azure Load Testing, replica 증가 관찰 | |
| T+2:35 – 2:50 | 8. WAF 보안 테스트 + 로그 분석 | SQLi/XSS/Bot 차단, Detection ↔ Prevention, KQL | |
| T+2:50 – 3:00 | 9. 정리 & Q&A | 검증 체크리스트, 리소스 정리 안내 | |

> 💡 진행이 늦은 참가자는 각 모듈 끝의 **⌨️ CLI 따라잡기** 블록을 Cloud Shell에 붙여 넣어 바로 다음 모듈로 넘어갑니다.

---

## 4. 사전 준비 사항

### 4.1 강사 / MS 준비 체크리스트

- [ ] 실습 구독 준비, 참가자 수 + 여유 계정(예: `user01` ~ `user25`) 발급(Entra ID)
- [ ] 참가자별 리소스 그룹 `rg-hfn-lab-userXX` 생성(Korea Central)과 RG 범위 역할 할당
  - **기여자(Contributor)**
  - **역할 기반 액세스 제어 관리자(Role Based Access Control Administrator)** – Managed Identity에 `AcrPull`·`Key Vault Secrets User`를, 본인에게 `Key Vault Secrets Officer`를 할당하는 데 필요. 조건(Condition)으로 이 3개 역할만 할당할 수 있게 제한 권장
- [ ] 리소스 공급자 미리 등록: `Microsoft.App`, `Microsoft.ContainerRegistry`, `Microsoft.KeyVault`, `Microsoft.ManagedIdentity`, `Microsoft.DBforPostgreSQL`, `Microsoft.Network`, `Microsoft.OperationalInsights`, `Microsoft.Insights`, `Microsoft.LoadTestService`
- [ ] 할당량(Quota) 확인과 증설 요청
  - Container Apps 환경 수(구독·리전당 기본 한도 있음)
  - PostgreSQL 유연한 서버 vCore(Burstable B2ats_v2 × 참가자 수, 리전 SKU 재고 확인)
  - Standard Public IP, Application Gateway 수
  - Azure Load Testing 동시 실행 엔진 수
- [ ] Azure Policy 확인(허용 리전·SKU 제한, NSG 필수 정책 등이 실습을 막지 않는지)
- [ ] 소스 리포지토리 공개와 Cloud Shell에서 `git clone` 가능 여부 확인
- [ ] 실습 구독에서 ACR Tasks(`az acr build`) 실행 가능 여부 확인. 막혀 있으면 대체용 공개 이미지를 준비해서 `az acr import`로 안내
- [ ] Container Apps 환경 Private Endpoint 추가 요금(Private Link + Dedicated Plan Management) 확인
- [ ] 리허설: 전체 시나리오를 처음부터 끝까지 진행하며 화면 캡처, 소요 시간 측정
- [ ] 따라잡기용 CLI 스크립트(`scripts/`) 검증
- [ ] 계정 정보 배포 방식 결정(개별 카드/메일), 실습 종료 후 계정·리소스 회수 계획

### 4.2 참가자 준비

- 개인 노트북(Windows/macOS), 최신 Edge 또는 Chrome
- 회사 프록시·방화벽에서 `portal.azure.com`, `shell.azure.com` 접속 가능 여부
- 받은 실습 계정(`userXX@<tenant>`)과 초기 암호

---

## 5. 리소스 명명 규칙 & IP 계획

| 리소스 | 이름 | 비고 |
| --- | --- | --- |
| 리소스 그룹 | `rg-hfn-lab-userXX` | 강사가 미리 생성 |
| VNet | `vnet-hfn-userXX` | `10.10.0.0/16` |
| 서브넷 (AGW) | `snet-agw` | `10.10.1.0/24` – AGW 전용 |
| 서브넷 (ACA) | `snet-aca` | `10.10.2.0/23` – `Microsoft.App/environments` 위임 |
| 서브넷 (PE) | `snet-pe` | `10.10.10.0/24` |
| PostgreSQL | `pg-hfn-userXX-<suffix>` | 전역 고유 이름 필요 |
| Private Endpoint (PG) | `pe-pg-hfn-userXX` | |
| Container Registry | `acrhfnuserXX<suffix>` | 영문 소문자·숫자만, 전역 고유, Basic |
| Key Vault | `kv-hfn-userXX-<suffix>` | 전역 고유, RBAC 권한 모델 |
| Managed Identity | `id-hfn-userXX` | 사용자 할당 |
| Log Analytics | `log-hfn-userXX` | |
| Container Apps 환경 | `cae-hfn-userXX` | VNet 통합(External). 모듈 5에서 퍼블릭 접근 차단 |
| Private Endpoint (ACA) | `pe-cae-hfn-userXX` | |
| Container App | `ca-signage-hub` | |
| WAF Policy | `wafp-hfn-userXX` | |
| Application Gateway | `agw-hfn-userXX` | WAF_v2 |
| Public IP | `pip-agw-hfn-userXX` | Standard, Static |
| Azure Load Testing | `lt-hfn-userXX` | |

> 참가자별로 RG가 분리되어 있고 VNet Peering을 하지 않으므로 모든 참가자가 같은 주소 대역(10.10.0.0/16)을 써도 됩니다.

---

## 6. 실습 모듈 (Step-by-Step)

> 표기 규칙
> - `버튼/메뉴` : Azure Portal(한국어 UI) 라벨
> - 📸 **[CAPTURE 모듈-순번]** : 리허설 때 캡처할 화면과 저장할 파일 이름
> - ✅ : 확인 포인트
> - ⌨️ **CLI 따라잡기** : 늦은 참가자 또는 강사 사전 검증용

---

### 모듈 0. 사전 준비 (15분)

#### 0-1. Azure Portal 로그인

1. InPrivate/시크릿 창에서 [https://portal.azure.com](https://portal.azure.com) 에 접속합니다.
2. 받은 실습 계정으로 로그인하고 처음 로그인할 때 암호를 바꿉니다(MFA 등록 안내가 나오면 따릅니다).
3. 오른쪽 위 `설정(⚙)` → `언어 + 지역`에서 언어를 **한국어**로 맞춥니다(캡처 화면과 같게).

> 📸 **[CAPTURE 00-02]** 로그인 후 Portal 홈 → `images/00-02-portal-home.png`

#### 0-2. 테넌트 / 구독 / 권한 구조 확인 (다중 Account 개념 연결)

1. 상단 검색창에 `구독`을 입력해서 이동하고 할당받은 구독을 확인합니다.
2. `리소스 그룹` → `rg-hfn-lab-userXX` → 왼쪽 `액세스 제어(IAM)` → `내 액세스 보기`를 클릭합니다.
3. ✅ **기여자(Contributor)** 와 **역할 기반 액세스 제어 관리자** 역할이 **리소스 그룹 범위**로 할당되어 있는지 확인합니다.
   - 역할 기반 액세스 제어 관리자는 모듈 3에서 Managed Identity와 본인에게 ACR·Key Vault 권한을 줄 때 필요합니다.
4. (설명) AWS의 Organizations → OU → Account → IAM Role 구조가 Azure에서는 **Entra 테넌트 → 관리 그룹 → 구독 → 리소스 그룹 + RBAC**에 대응합니다.

> 📸 **[CAPTURE 00-03]** RG `내 액세스 보기` 화면 → `images/00-03-rbac-my-access.png`

#### 0-3. Cloud Shell 시작과 변수 설정

1. Portal 상단의 `Cloud Shell(>_)` 아이콘 → **Bash**를 선택합니다.
2. 스토리지 선택 화면에서 `스토리지 계정이 필요하지 않음`(임시 세션)을 선택하고 구독을 지정합니다.
3. 아래 변수를 파일로 저장하고 불러옵니다. **`USER_ID`만 본인 번호로 바꿉니다.**

```bash
cat > ~/hfn-lab.env <<'EOF'
export USER_ID="user01"                      # ← 본인 번호로 변경
export LOCATION="koreacentral"
export RG="rg-hfn-lab-${USER_ID}"
export SUFFIX="$(echo -n "${USER_ID}$(az account show --query id -o tsv)" | md5sum | cut -c1-5)"
export VNET="vnet-hfn-${USER_ID}"
export PG="pg-hfn-${USER_ID}-${SUFFIX}"
export PG_ADMIN="hfnadmin"
export PG_DB="signagedb"
export LAW="log-hfn-${USER_ID}"
export ACR="acrhfn${USER_ID}${SUFFIX}"
export IMAGE="hfn-signage-hub:1.0"
export KV="kv-hfn-${USER_ID}-${SUFFIX}"
export UAMI="id-hfn-${USER_ID}"
export ACA_ENV="cae-hfn-${USER_ID}"
export APP="ca-signage-hub"
export WAF_POLICY="wafp-hfn-${USER_ID}"
export REPO_URL="https://github.com/Anna-Jeong-MS/azure-modernize-app-workshop.git"
export AGW="agw-hfn-${USER_ID}"
export AGW_PIP="pip-agw-hfn-${USER_ID}"
export ALT="lt-hfn-${USER_ID}"
EOF
source ~/hfn-lab.env
echo "RG=$RG / PG=$PG / ACR=$ACR / KV=$KV"
```

4. PostgreSQL 관리자 암호는 파일에 저장하지 않고 세션 변수로만 입력합니다.

```bash
read -s -p "PostgreSQL 관리자 암호(8자 이상, 대/소문자·숫자·특수문자): " PG_PASSWORD; echo; export PG_PASSWORD
```

> 💡 Cloud Shell이 다시 연결되면 `source ~/hfn-lab.env`를 실행하고 암호를 다시 입력합니다(임시 세션에서는 파일도 사라질 수 있으니 위 블록을 메모장에 보관합니다).

> 📸 **[CAPTURE 00-04]** Cloud Shell 변수 설정 결과 → `images/00-04-cloudshell-env.png`

#### 0-4. 실습 소스 코드 가져오기

```bash
git clone $REPO_URL ~/hfn-workshop
ls ~/hfn-workshop/app            # Dockerfile, main.py, db.py, templates/, static/
az extension add --name containerapp --upgrade --yes
```

> 📸 **[CAPTURE 00-05]** `git clone` 결과와 `app/` 폴더 목록 → `images/00-05-git-clone.png`

---

### 모듈 1. 네트워크 구성 (10분)

#### 1-1. 가상 네트워크 생성

1. 상단 검색창에서 `가상 네트워크` → `만들기`를 클릭합니다.
2. `기본 사항` 탭
   - 구독: 할당받은 구독
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 가상 네트워크 이름: `vnet-hfn-userXX`
   - 지역: `(Asia Pacific) Korea Central`
3. `IP 주소` 탭
   - IPv4 주소 공간: `10.10.0.0/16`
   - 기본(default) 서브넷을 삭제하고 아래 3개 서브넷을 추가합니다.

| 서브넷 이름 | 시작 주소 | 크기 | 추가 설정 |
| --- | --- | --- | --- |
| `snet-agw` | `10.10.1.0` | `/24` | 없음 (AGW 전용, 다른 리소스 배치 금지) |
| `snet-aca` | `10.10.2.0` | `/23` | `서브넷 위임`: `Microsoft.App/environments` |
| `snet-pe` | `10.10.10.0` | `/24` | 없음 |

4. `검토 + 만들기` → `만들기`를 클릭합니다.

> 📸 **[CAPTURE 01-01]** VNet `기본 사항` 탭 → `images/01-01-vnet-basics.png`
> 📸 **[CAPTURE 01-02]** `snet-aca` 서브넷 위임 설정 → `images/01-02-subnet-aca-delegation.png`
> 📸 **[CAPTURE 01-03]** 서브넷 3개 목록 → `images/01-03-subnets.png`

✅ 확인 포인트

- AGW v2는 **전용 서브넷**이 필요합니다(VNet Injection). 다른 리소스와 같은 서브넷을 쓸 수 없습니다.
- Workload profiles 형식의 Container Apps 환경은 `Microsoft.App/environments`로 **위임된 서브넷**이 필요합니다(최소 /27, 실습에서는 넉넉하게 /23).
- (AWS 비교) Azure 서브넷은 AZ에 묶이지 않고 리전 전체에 걸칩니다. AWS처럼 AZ마다 서브넷을 따로 만들 필요가 없습니다.

<details>
<summary>⌨️ CLI 따라잡기</summary>

```bash
source ~/hfn-lab.env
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

### 모듈 2. Azure Database for PostgreSQL + Private Endpoint (20분)

#### 2-1. PostgreSQL 유연한 서버 생성 (Private Endpoint 포함)

1. 검색창에서 `Azure Database for PostgreSQL 유연한 서버` → `만들기`를 클릭합니다.
2. `기본 사항` 탭
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 서버 이름: `pg-hfn-userXX-<suffix>` (Cloud Shell에서 `echo $PG`로 확인)
   - 지역: `Korea Central`
   - PostgreSQL 버전: `16`
   - 워크로드 유형: `개발` → 컴퓨팅 + 스토리지: **Burstable, Standard_B2ats_v2, 32 GiB** (리허설: B1ms/B2s는 `SkuNotAvailable`)
   - 고가용성: 사용 안 함
   - 인증 방법: `PostgreSQL 인증만`
   - 관리자 사용자 이름: `hfnadmin` / 암호: 모듈 0에서 정한 암호
3. `네트워킹` 탭
   - 연결 방법: **`공용 액세스(허용된 IP 주소) 및 프라이빗 엔드포인트`**
   - 방화벽 규칙: **아무것도 추가하지 않음**
   - `프라이빗 엔드포인트` 섹션 → `+ 프라이빗 엔드포인트 추가`
     - 이름: `pe-pg-hfn-userXX`
     - 가상 네트워크: `vnet-hfn-userXX` / 서브넷: `snet-pe`
     - 프라이빗 DNS 영역과 통합: `예` → `privatelink.postgres.database.azure.com` (새로 만들기)
4. `검토 + 만들기` → `만들기`를 클릭합니다. ⏳ 약 5~10분 걸립니다.

> 📸 **[CAPTURE 02-01]** PostgreSQL `기본 사항` 탭 → `images/02-01-pg-basics.png`
> 📸 **[CAPTURE 02-02]** `네트워킹` 탭 연결 방법 선택 → `images/02-02-pg-networking.png`
> 📸 **[CAPTURE 02-03]** 프라이빗 엔드포인트 추가 창 → `images/02-03-pg-add-pe.png`

> 🗣️ **배포 대기 중 설명**: Private Endpoint는 VNet 서브넷 안에 NIC(사설 IP)를 만들어 PaaS에 연결합니다. 클라이언트는 같은 FQDN(`*.postgres.database.azure.com`)을 쓰지만, VNet에 연결된 Private DNS Zone 덕분에 **사설 IP**로 확인됩니다. 애플리케이션 연결 문자열을 바꿀 필요가 없습니다(Route 53 Private Hosted Zone + Interface Endpoint와 비교).

> 💡 빠른 참가자는 배포를 기다리는 동안 **모듈 3-1(Container Registry 생성)** 을 먼저 시작해도 됩니다.

#### 2-2. 데이터베이스 생성

1. 배포가 끝나면 `리소스로 이동` → 왼쪽 `설정` > `데이터베이스` → `+ 추가`를 클릭합니다.
2. 이름에 `signagedb`를 입력하고 `저장`합니다.

> 📸 **[CAPTURE 02-04]** 데이터베이스 목록 → `images/02-04-pg-database.png`

#### 2-3. Public 접근 차단

1. 왼쪽 `설정` > `네트워킹`으로 이동합니다.
2. **`공용 IP 주소를 사용하여 인터넷을 통해 이 리소스에 대한 공용 액세스 허용`** 체크를 해제하고 `저장`합니다.
3. ✅ 같은 화면 아래 프라이빗 엔드포인트 연결 상태가 **승인됨(Approved)** 인지 확인합니다.

> 📸 **[CAPTURE 02-05]** 공용 액세스 해제 + PE 승인 상태 → `images/02-05-pg-public-disabled.png`

#### 2-4. Private Endpoint / DNS 확인

1. 리소스 그룹에서 `pe-pg-hfn-userXX` → `DNS 구성`을 클릭합니다.
   - ✅ FQDN `pg-hfn-userXX-xxxxx.privatelink.postgres.database.azure.com` → `10.10.10.x`
2. 리소스 그룹에서 `privatelink.postgres.database.azure.com` → `가상 네트워크 링크`를 클릭합니다.
   - ✅ `vnet-hfn-userXX`에 링크되어 있는지 확인합니다.
3. Cloud Shell(VNet 외부)에서 접속을 시도해서 **실패**하는지 확인합니다.

```bash
nslookup $PG.postgres.database.azure.com     # 공용 DNS 응답 (사설 IP가 아님)
psql "host=$PG.postgres.database.azure.com port=5432 dbname=$PG_DB user=$PG_ADMIN sslmode=require" -c "select 1"
# → 연결 거부/시간 초과가 정상 (Public access Disabled)
```

> 📸 **[CAPTURE 02-06]** PE `DNS 구성` → `images/02-06-pe-dns-config.png`
> 📸 **[CAPTURE 02-07]** Private DNS 영역 A 레코드 → `images/02-07-private-dns-pg.png`
> 📸 **[CAPTURE 02-08]** Cloud Shell에서 접속 실패 → `images/02-08-pg-public-denied.png`

<details>
<summary>⌨️ CLI 따라잡기</summary>

```bash
source ~/hfn-lab.env
az postgres flexible-server create -g $RG -n $PG -l $LOCATION \
  --version 16 --tier Burstable --sku-name Standard_B2ats_v2 --storage-size 32 \
  --admin-user $PG_ADMIN --admin-password "$PG_PASSWORD" \
  --public-access Disabled --yes
az postgres flexible-server db create -g $RG -s $PG -n $PG_DB
az postgres flexible-server parameter set -g $RG -s $PG -n max_connections --value 50
az postgres flexible-server restart -g $RG -n $PG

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

### 모듈 3. Container Registry 이미지 업로드 + Key Vault + Managed Identity (20분)

> 이 모듈에서 만드는 것
> - **Azure Container Registry(ACR)**: 데모 앱 이미지 저장소 (AWS ECR)
> - **사용자 할당 Managed Identity**: Container App이 ACR·Key Vault에 접근할 때 쓰는 ID (AWS ECS Task Role). 암호나 액세스 키가 필요 없습니다.
> - **Key Vault**: DB 암호 저장소 (AWS Secrets Manager)

#### 3-1. Container Registry 생성

1. 검색창에서 `컨테이너 레지스트리` → `만들기`를 클릭합니다.
2. `기본 사항` 탭
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 레지스트리 이름: `acrhfnuserXX<suffix>` (Cloud Shell에서 `echo $ACR`로 확인)
   - 위치: `Korea Central`
   - 가격 책정 계획: **Basic**
3. `검토 + 만들기` → `만들기`를 클릭합니다(약 1분).

> 📸 **[CAPTURE 03-01]** 컨테이너 레지스트리 `기본 사항` → `images/03-01-acr-create.png`

#### 3-2. 이미지 빌드 & 업로드 (ACR Tasks)

로컬에 Docker가 없어도 ACR이 클라우드에서 Dockerfile을 빌드하고 레지스트리에 바로 올립니다(`linux/amd64`).

1. Cloud Shell에서 실행합니다.

```bash
source ~/hfn-lab.env
cd ~/hfn-workshop
az acr build --registry $ACR --image $IMAGE ./app
```

2. ✅ 출력 마지막에 `Run ID: ca1 was successful after ...`가 보이면 성공입니다.
3. Portal에서 ACR → `서비스` > `리포지토리` → `hfn-signage-hub` → 태그 `1.0`이 있는지 확인합니다.

> 📸 **[CAPTURE 03-02]** `az acr build` 성공 출력 → `images/03-02-acr-build.png`
> 📸 **[CAPTURE 03-03]** 리포지토리와 태그 → `images/03-03-acr-repository.png`

> 💡 실습 구독에서 ACR Tasks가 막혀 있으면 강사가 공지한 이미지를 가져옵니다.
> `az acr import --name $ACR --source <강사 공지 이미지> --image $IMAGE`

> 🗣️ **설명**: `az acr build`는 AWS CodeBuild로 빌드해서 ECR에 push하는 과정을 명령 한 줄로 처리합니다. 운영에서는 GitHub Actions/Azure DevOps 파이프라인에서 같은 명령을 씁니다.

#### 3-3. 사용자 할당 Managed Identity 생성

1. 검색창에서 `관리 ID` → `만들기`를 클릭합니다.
2. 리소스 그룹 `rg-hfn-lab-userXX`, 지역 `Korea Central`, 이름 `id-hfn-userXX` → `검토 + 만들기` → `만들기`

> 📸 **[CAPTURE 03-04]** 관리 ID 생성 → `images/03-04-uami-create.png`

#### 3-4. ACR Pull 권한 부여

1. ACR `acrhfnuserXX...` → `액세스 제어(IAM)` → `+ 추가` → `역할 할당 추가`
2. `역할` 탭: **AcrPull** 선택 → `다음`
3. `구성원` 탭: 액세스 할당 대상 `관리 ID` → `+ 구성원 선택` → 관리 ID `사용자 할당 관리 ID` → `id-hfn-userXX` → `선택`
4. `검토 + 할당` → `검토 + 할당`

> 📸 **[CAPTURE 03-05]** ACR 역할 할당(AcrPull → id-hfn-userXX) → `images/03-05-acr-acrpull.png`

#### 3-5. Key Vault 생성

1. 검색창에서 `키 자격 증명 모음` → `만들기`를 클릭합니다.
2. `기본 사항` 탭
   - 리소스 그룹 `rg-hfn-lab-userXX`, 이름 `kv-hfn-userXX-<suffix>` (`echo $KV`), 지역 `Korea Central`, 가격 책정 계층 `표준`
   - 삭제된 자격 증명 모음 보존 일수 `7` / 제거 보호 `사용 안 함` (실습용)
3. `액세스 구성` 탭: 권한 모델 **Azure 역할 기반 액세스 제어(권장)**
4. `네트워킹` 탭: 기본값(공용 액세스 사용) 유지
5. `검토 + 만들기` → `만들기`

> 📸 **[CAPTURE 03-06]** Key Vault `액세스 구성`(RBAC) → `images/03-06-kv-create.png`

#### 3-6. Key Vault 권한 부여

RBAC 권한 모델에서는 Key Vault를 만든 사람도 Secret을 읽거나 쓸 수 없습니다. **관리 평면(리소스 관리)** 과 **데이터 평면(Secret 읽기·쓰기)** 권한이 분리되어 있기 때문입니다.

Key Vault → `액세스 제어(IAM)` → `+ 추가` → `역할 할당 추가`를 두 번 진행합니다.

| 역할 | 할당 대상 | 용도 |
| --- | --- | --- |
| `Key Vault Secrets Officer` (Key Vault 비밀 담당자) | 사용자 → **본인 계정** | Secret 생성 |
| `Key Vault Secrets User` (Key Vault 비밀 사용자) | 관리 ID → `id-hfn-userXX` | Container App이 Secret 읽기 |

> 📸 **[CAPTURE 03-07]** Key Vault 역할 할당 목록 → `images/03-07-kv-rbac.png`

> ⏳ 역할 할당이 반영되기까지 1~2분 걸릴 수 있습니다. 다음 단계에서 권한 오류가 나면 잠시 후 다시 시도합니다.

#### 3-7. DB 암호를 Secret으로 저장

1. Key Vault → `개체` > `비밀` → `+ 생성/가져오기`
   - 이름 `pg-password` / 비밀 값: PostgreSQL 관리자 암호 → `만들기`
2. 만든 비밀을 클릭하고 현재 버전을 열어 **비밀 식별자**를 확인합니다.
3. 모듈 4에서는 **버전을 뺀 URI**를 씁니다: `https://kv-hfn-userXX-xxxxx.vault.azure.net/secrets/pg-password`
   - 버전을 생략하면 Container Apps가 최신 버전을 주기적으로 다시 가져옵니다. 암호를 바꿔도(회전) 앱 설정을 고칠 필요가 없습니다.

> 📸 **[CAPTURE 03-08]** Secret 생성 결과 → `images/03-08-kv-secret.png`

> 🗣️ **설명**: ECS Task Definition의 `secrets.valueFrom`(Secrets Manager ARN) + Task IAM Role 조합이 Azure에서는 **Container Apps Key Vault 참조 + Managed Identity**입니다.

<details>
<summary>⌨️ CLI 따라잡기</summary>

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
sleep 60   # RBAC 반영 대기
az keyvault secret set --vault-name $KV -n pg-password --value "$PG_PASSWORD" -o none
```

</details>

---

### 모듈 4. Container Apps 배포 (퍼블릭 엔드포인트) + 동작 확인 (20분)

> AGW를 붙이기 전에 **퍼블릭 엔드포인트로 앱이 제대로 배포됐는지 먼저 확인**합니다. 나중에 문제가 생기면 앱 문제인지 네트워크(Private Endpoint·AGW) 문제인지 나눠서 볼 수 있습니다.

#### 4-1. Log Analytics 작업 영역 생성

1. 검색창에서 `Log Analytics 작업 영역` → `만들기`를 클릭합니다.
2. 리소스 그룹 `rg-hfn-lab-userXX`, 이름 `log-hfn-userXX`, 지역 `Korea Central`로 정하고 `검토 + 만들기` → `만들기`를 클릭합니다.

> 📸 **[CAPTURE 04-01]** Log Analytics 생성 → `images/04-01-law.png`

#### 4-2. Container App + 환경 생성 (ACR 이미지 사용)

1. 검색창에서 `컨테이너 앱` → `만들기` → `컨테이너 앱`을 클릭합니다.
2. `기본 사항` 탭
   - 리소스 그룹: `rg-hfn-lab-userXX`
   - 컨테이너 앱 이름: `ca-signage-hub`
   - 배포 원본: `컨테이너 이미지`
   - 지역: `Korea Central`
   - Container Apps 환경: `새 환경 만들기`
     - `기본 사항`: 환경 이름 `cae-hfn-userXX`, 환경 유형 **워크로드 프로필**, 영역 중복 사용 안 함
     - `모니터링`: Log Analytics `log-hfn-userXX`
     - `네트워킹`
       - 공용 네트워크 액세스: **사용(Enable)**
       - 자체 가상 네트워크 사용: **예** → VNet `vnet-hfn-userXX`, 인프라 서브넷 `snet-aca`
       - 가상 IP: **외부(External)**
     - `만들기`
3. `컨테이너` 탭
   - 빠른 시작 이미지 사용: **해제**
   - 이미지 원본: **Azure Container Registry**
   - 레지스트리 `acrhfnuserXX<suffix>.azurecr.io` / 이미지 `hfn-signage-hub` / 이미지 태그 `1.0`
   - 인증 유형: **관리 ID** → `id-hfn-userXX` (사용자 할당)
   - 워크로드 프로필: `Consumption`, CPU `0.5`, 메모리 `1Gi`
   - 환경 변수(암호는 4-3에서 Key Vault 참조로 추가)

| 이름 | 원본 | 값 |
| --- | --- | --- |
| `PGHOST` | 수동 입력 | `pg-hfn-userXX-xxxxx.postgres.database.azure.com` |
| `PGPORT` | 수동 입력 | `5432` |
| `PGDATABASE` | 수동 입력 | `signagedb` |
| `PGUSER` | 수동 입력 | `hfnadmin` |
| `PGSSLMODE` | 수동 입력 | `require` |
| `SIMULATED_LATENCY_MS` | 수동 입력 | `100` |

4. `수신` 탭
   - 수신: **사용**
   - 수신 트래픽: **`어디서나 트래픽 허용`**
   - 수신 유형: `HTTP` / 대상 포트: `8000` / 비보안 연결: 허용 안 함
5. `검토 + 만들기` → `만들기`를 클릭합니다. ⏳ 환경 생성까지 약 5~10분 걸립니다.

> 📸 **[CAPTURE 04-02]** 컨테이너 앱 `기본 사항` → `images/04-02-aca-basics.png`
> 📸 **[CAPTURE 04-03]** 환경 `네트워킹` (공용 액세스 사용 / VNet / 외부) → `images/04-03-aca-env-networking.png`
> 📸 **[CAPTURE 04-04]** `컨테이너` 탭 (ACR 이미지, 관리 ID 인증, 환경 변수) → `images/04-04-aca-container.png`
> 📸 **[CAPTURE 04-05]** `수신` 탭 → `images/04-05-aca-ingress.png`

> 🗣️ **배포 대기 중 설명**
> - 가상 IP `외부` + 공용 네트워크 액세스 `사용`이면 인터넷에서 바로 접속됩니다. 동작을 확인한 뒤 모듈 5에서 **공용 네트워크 액세스만 `사용 안 함`으로 바꾸고 Private Endpoint를 붙입니다**. 환경을 다시 만들 필요가 없습니다.
> - 가상 IP `내부(Internal)`는 만든 뒤 외부로 바꿀 수 없습니다. 그래서 "먼저 공개 확인 → 나중에 비공개" 흐름에서는 `외부`로 만듭니다.
> - VNet 통합은 **아웃바운드**(앱 → PostgreSQL Private Endpoint)에 필요합니다. 인바운드 공개 여부와는 별개입니다.

> 💡 첫 리비전은 아직 `PGPASSWORD`가 없어서 DB 연결을 5초마다 다시 시도합니다(화면에 "서비스 점검 중" 표시). 4-3에서 Secret을 연결하면 해결됩니다.

#### 4-3. Key Vault 참조 Secret 연결

1. `ca-signage-hub` → 왼쪽 `보안` > `비밀` → `+ 추가`
   - 키: `pg-password`
   - 형식: **Key Vault 참조**
   - Key Vault 비밀 URL: `https://kv-hfn-userXX-xxxxx.vault.azure.net/secrets/pg-password` (버전 없는 URI)
   - 관리 ID: `id-hfn-userXX`
   - `추가`
2. 왼쪽 `애플리케이션` > `컨테이너` → `편집 및 배포` → 컨테이너 선택 → `환경 변수`에 아래 값을 추가합니다.
   - 이름 `PGPASSWORD` / 원본 **`비밀 참조`** / 값 `pg-password`
3. `저장` → `만들기`를 클릭해서 새 리비전을 배포합니다.

> 📸 **[CAPTURE 04-06]** Key Vault 참조 비밀 추가 → `images/04-06-aca-kv-secret.png`
> 📸 **[CAPTURE 04-07]** 환경 변수 비밀 참조 → `images/04-07-aca-env-secretref.png`

> 💡 관리 ID 목록에 `id-hfn-userXX`가 없으면 `보안` > `ID` > `사용자 할당` 탭에서 먼저 추가합니다.

#### 4-4. 퍼블릭 엔드포인트로 동작 확인

1. `ca-signage-hub` → `개요`에서 **애플리케이션 URL**(`https://ca-signage-hub.<고유 이름>.koreacentral.azurecontainerapps.io`)을 클릭합니다.
2. ✅ HFN Signage Hub 대시보드가 보이는지 확인합니다.
3. ✅ 화면 하단 상태 바 확인
   - `Served by`: 복제본 이름
   - `Client IP (X-Forwarded-For)`: 내 공인 IP (`via Application Gateway` 표시 없음 → 직접 접속)
   - `DB pg-hfn-...postgres.database.azure.com → 10.10.10.x` + `Private Endpoint` ← 앱은 이미 Private Endpoint로 DB에 접속 중
4. Cloud Shell에서도 확인합니다.

```bash
source ~/hfn-lab.env
export APP_FQDN=$(az containerapp show -g $RG -n $APP --query properties.configuration.ingress.fqdn -o tsv)
echo "export APP_FQDN=$APP_FQDN" >> ~/hfn-lab.env
curl -s https://$APP_FQDN/readyz; echo        # {"status":"ready", ...}
curl -s https://$APP_FQDN/api/info | jq .     # db_private: true, db_ready: true
```

5. `모니터링` > `로그 스트림`에서 앱 시작 로그를 확인합니다.
   - ✅ `DB connected: pg-hfn-... (10.10.10.x)` / `schema initialized` / `seed completed`
6. `애플리케이션` > `리비전 및 복제본`에서 최신 리비전이 **실행 중**인지 확인합니다.

> 📸 **[CAPTURE 04-08]** 퍼블릭 URL로 접속한 대시보드 → `images/04-08-app-public-dashboard.png`
> 📸 **[CAPTURE 04-09]** `/api/info` 결과 → `images/04-09-app-public-info.png`
> 📸 **[CAPTURE 04-10]** 로그 스트림 DB 연결 성공 → `images/04-10-aca-logstream.png`
> 📸 **[CAPTURE 04-11]** 리비전 및 복제본 → `images/04-11-aca-revisions.png`

✅ 여기까지 성공하면 **ACR 이미지, Key Vault 연동, DB Private Endpoint 연결이 모두 정상**입니다. 이후 문제는 네트워크 경로(모듈 5~6)에서만 찾으면 됩니다.

<details>
<summary>⌨️ CLI 따라잡기</summary>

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

az containerapp create -g $RG -n $APP --environment $ACA_ENV \
  --image $ACR.azurecr.io/$IMAGE \
  --registry-server $ACR.azurecr.io --registry-identity $UAMI_ID \
  --user-assigned $UAMI_ID \
  --target-port 8000 --ingress external --cpu 0.5 --memory 1.0Gi \
  --secrets "pg-password=keyvaultref:${KV_SECRET_URI},identityref:${UAMI_ID}" \
  --env-vars PGHOST=$PG.postgres.database.azure.com PGPORT=5432 PGDATABASE=$PG_DB \
             PGUSER=$PG_ADMIN PGPASSWORD=secretref:pg-password PGSSLMODE=require \
             SIMULATED_LATENCY_MS=100

export APP_FQDN=$(az containerapp show -g $RG -n $APP --query properties.configuration.ingress.fqdn -o tsv)
echo "export APP_FQDN=$APP_FQDN" >> ~/hfn-lab.env
curl -s https://$APP_FQDN/api/info | jq .
```

</details>

---

### ☕ 휴식 (10분)

---

### 모듈 5. Container Apps 비공개 전환 (10분)

퍼블릭 엔드포인트로 동작을 확인했으니 인터넷에서 앱으로 바로 들어오는 경로를 막고, VNet 안의 **Private Endpoint로만** 접근하게 바꿉니다. 다음 모듈의 AGW가 이 Private Endpoint를 거쳐 앱에 연결됩니다.

#### 5-1. 공용 네트워크 액세스 사용 안 함

1. `cae-hfn-userXX` → 왼쪽 `설정` > `네트워킹`으로 이동합니다.
2. 공용 네트워크 액세스를 **사용 안 함**으로 바꾸고 `저장`합니다.

> 📸 **[CAPTURE 05-01]** 환경 `네트워킹` 공용 액세스 사용 안 함 → `images/05-01-aca-public-disabled.png`

#### 5-2. Container Apps 환경 Private Endpoint 생성

1. 검색창에서 `프라이빗 엔드포인트` → `만들기`를 클릭합니다.
2. `기본 사항` 탭: 리소스 그룹 `rg-hfn-lab-userXX`, 이름 `pe-cae-hfn-userXX`, 지역 `Korea Central`
3. `리소스` 탭
   - 연결 방법: `내 디렉터리에서 Azure 리소스에 연결`
   - 리소스 종류: `Microsoft.App/managedEnvironments`
   - 리소스: `cae-hfn-userXX` / 대상 하위 리소스: `managedEnvironments`
4. `가상 네트워크` 탭: VNet `vnet-hfn-userXX`, 서브넷 `snet-pe`
5. `DNS` 탭: 프라이빗 DNS 영역과 통합 `예` → `privatelink.koreacentral.azurecontainerapps.io`
6. `검토 + 만들기` → `만들기` (약 2분)

> 📸 **[CAPTURE 05-02]** Private Endpoint `리소스` 탭 → `images/05-02-pe-aca-resource.png`
> 📸 **[CAPTURE 05-03]** Private Endpoint `DNS` 탭 → `images/05-03-pe-aca-dns.png`

#### 5-3. 차단과 사설 DNS 확인

1. `pe-cae-hfn-userXX` → `DNS 구성`
   - ✅ `<환경 고유 이름>.privatelink.koreacentral.azurecontainerapps.io` → `10.10.10.x`
2. 노트북 브라우저에서 앱 URL을 새로고침합니다.
   - ✅ `The public network access on this managed environment is disabled...` 메시지가 나오면 정상(차단)
3. Cloud Shell에서도 확인합니다.

```bash
source ~/hfn-lab.env
curl -s -o /dev/null -w "%{http_code}\n" https://$APP_FQDN/healthz   # 200이 아니면 정상(차단)
```

4. 로그 스트림은 계속 정상입니다. 바뀜 것은 **인바운드 경로뿐**이고 앱과 DB 연결은 그대로입니다.

> 📸 **[CAPTURE 05-04]** PE `DNS 구성` → `images/05-04-pe-aca-dns-config.png`
> 📸 **[CAPTURE 05-05]** 브라우저 차단 메시지 → `images/05-05-aca-public-blocked.png`

> 🗣️ **설명**: Container Apps 환경 Private Endpoint는 환경 단위로 붙습니다. 환경 안의 모든 앱 FQDN이 `privatelink` CNAME을 거쳐 같은 사설 IP로 확인되고, Host 헤더로 앱을 구분합니다. (AWS 비교: 공개 ALB 대신 VPC Endpoint Service(PrivateLink)로만 서비스를 노출하는 것과 비슷)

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

### 모듈 6. Application Gateway WAF v2 구성 (30분)

#### 6-1. Application Gateway 생성 (WAF Policy 포함)

1. 검색창에서 `애플리케이션 게이트웨이` → `만들기`를 클릭합니다.
2. `기본 사항` 탭
   - 리소스 그룹 `rg-hfn-lab-userXX`, 이름 `agw-hfn-userXX`, 지역 `Korea Central`
   - 계층: **WAF V2**
   - 자동 크기 조정: **예** / 최소 인스턴스 `1` / 최대 인스턴스 `3`
   - 가용성 영역: 기본값
   - WAF 정책: `새로 만들기` → 이름 `wafp-hfn-userXX`
   - 가상 네트워크 `vnet-hfn-userXX` / 서브넷 **`snet-agw`**
3. `프런트 엔드` 탭
   - 프런트 엔드 IP 주소 유형: `공용`
   - 공용 IP 주소: `새로 추가` → `pip-agw-hfn-userXX`
4. `백 엔드` 탭 → `백 엔드 풀 추가`
   - 이름: `pool-aca`
   - 대상 유형: `IP 주소 또는 FQDN` / 대상: **Container App FQDN** (`ca-signage-hub.xxxx.koreacentral.azurecontainerapps.io`, Cloud Shell에서 `echo $APP_FQDN`)
   - AGW는 VNet에 연결된 Private DNS로 이 FQDN을 **환경 Private Endpoint IP(10.10.10.x)** 로 확인합니다.
5. `구성` 탭 → `라우팅 규칙 추가`
   - 규칙 이름 `rule-aca`, 우선 순위 `100`
   - `수신기`: 이름 `listener-http`, 프런트 엔드 IP `공용`, 프로토콜 `HTTP`, 포트 `80`, 수신기 유형 `기본`
   - `백 엔드 대상`: 대상 유형 `백 엔드 풀` → `pool-aca`
     - 백 엔드 설정: `새로 추가`
       - 이름 `bes-aca-https`
       - 백 엔드 프로토콜 **HTTPS** / 포트 **443**
       - 잘 알려진 CA 인증서 사용: **예**
       - 새 호스트 이름으로 재정의: **예** → **`백 엔드 대상에서 호스트 이름 선택`**
   - `추가`
6. `검토 + 만들기` → `만들기`를 클릭합니다. ⏳ 약 5~10분 걸립니다.

> 📸 **[CAPTURE 06-01]** AGW `기본 사항` (WAF V2, 자동 크기 조정, 서브넷) → `images/06-01-agw-basics.png`
> 📸 **[CAPTURE 06-02]** 백 엔드 풀(FQDN) → `images/06-02-agw-backend-pool.png`
> 📸 **[CAPTURE 06-03]** 수신기 설정 → `images/06-03-agw-listener.png`
> 📸 **[CAPTURE 06-04]** 백 엔드 설정(HTTPS, 호스트 이름 재정의) → `images/06-04-agw-backend-settings.png`

> 🗣️ **핵심 포인트**: Container Apps 수신은 **Host 헤더**로 앱을 구분합니다. AGW가 원래 요청의 Host(Public IP)를 그대로 넘기면 404가 납니다. 반드시 **백 엔드 대상 FQDN으로 호스트 이름을 재정의**해야 합니다.

> ⏳ **배포 대기 중**: 모듈 7-2의 **Azure Load Testing 리소스 생성**을 미리 진행합니다.

#### 6-2. 사용자 지정 상태 프로브 구성

1. `agw-hfn-userXX` → `설정` > `상태 프로브` → `+ 추가`
   - 이름 `probe-aca-healthz`, 프로토콜 `HTTPS`
   - 백 엔드 설정에서 호스트 이름 선택: **예**
   - 경로: `/healthz`
   - 백 엔드 설정: `bes-aca-https`
2. `테스트` → 결과가 **정상**이면 `추가`를 클릭합니다.

> 📸 **[CAPTURE 06-05]** 상태 프로브 테스트 결과 → `images/06-05-agw-probe.png`

#### 6-3. 백 엔드 상태 확인과 접속 테스트

1. `모니터링` > `백 엔드 상태`에서 ✅ **정상(Healthy)** 인지 확인합니다.
2. `개요`에서 **프런트 엔드 공용 IP**를 복사하고 브라우저에서 `http://<AGW_IP>/`에 접속합니다.
3. ✅ HFN Signage Hub 대시보드가 보이는지 확인합니다.
4. ✅ 화면 하단 상태 바를 모듈 4-4(직접 접속)와 비교합니다.
   - `Served by: ca-signage-hub--xxxx-yyyy` (replica 이름)
   - `Client IP (X-Forwarded-For)`: 내 공인 IP + **`via Application Gateway`** 표시 ← AGW 경유 확인
   - `DB: pg-hfn-...postgres.database.azure.com → 10.10.10.x` ← **Private Endpoint 경유 확인**
5. `http://<AGW_IP>/api/info`에서도 `via_app_gateway: true`를 확인합니다.
6. 앱 URL(`https://$APP_FQDN`) 직접 접속은 여전히 **차단**되는지 다시 확인합니다. → 인터넷에서 앱으로 들어오는 길은 **AGW 하나뿐**입니다.

> 📸 **[CAPTURE 06-06]** 백 엔드 상태 정상 → `images/06-06-agw-backend-health.png`
> 📸 **[CAPTURE 06-07]** AGW 경유 대시보드(`via Application Gateway`) → `images/06-07-app-dashboard-agw.png`
> 📸 **[CAPTURE 06-08]** `/api/info` 결과(PE 사설 IP, via_app_gateway) → `images/06-08-app-info-agw.png`

#### 6-4. WAF 정책 확인 – Prevention 모드

1. 검색창에서 `Web Application Firewall 정책(WAF)` → `wafp-hfn-userXX`를 클릭합니다.
2. `개요`에서 정책 모드가 **검색**인 것을 확인하고 상단 **`방지 모드로 전환`** 을 클릭합니다(마법사로 만든 정책은 검색 모드로 생성됨).
3. `설정` > `관리형 규칙`
   - ✅ **Microsoft_DefaultRuleSet 2.2**가 적용되어 있는지 확인합니다.
4. `설정` > `연결된 애플리케이션 게이트웨이`에서 `agw-hfn-userXX`가 연결되어 있는지 확인합니다.

> 📸 **[CAPTURE 06-09]** 정책 설정(Prevention) → `images/06-09-waf-policy-settings.png`
> 📸 **[CAPTURE 06-10]** 관리형 규칙 → `images/06-10-waf-managed-rules.png`

#### 6-5. WAF 사용자 지정 규칙 추가 (악성 봇 차단)

1. WAF 정책 → `설정` > `사용자 지정 규칙` → `+ 사용자 지정 규칙 추가`
   - 이름 `BlockBadBot`, 상태 사용, 규칙 유형 `일치`, 우선 순위 `10`
   - 조건: 일치 형식 `문자열`, 일치 변수 `RequestHeaders` / 헤더 이름 `User-Agent`
   - 연산 `같음 아님` 해제(일치), 연산자 `포함`, 변환 `소문자`, 일치 값 `badbot`
   - 결과(작업): **트래픽 거부**
2. `추가` → `저장`

> 📸 **[CAPTURE 06-11]** 사용자 지정 규칙 → `images/06-11-waf-custom-rule.png`

#### 6-6. 진단 설정 (WAF / Access 로그를 Log Analytics로)

1. `agw-hfn-userXX` → `모니터링` > `진단 설정` → `+ 진단 설정 추가`
   - 이름 `diag-agw`
   - 로그: **allLogs** 체크, 메트릭: `AllMetrics` 체크
   - 대상: `Log Analytics 작업 영역으로 보내기` → `log-hfn-userXX` / 대상 테이블: **Azure 진단**
2. `저장`

> 📸 **[CAPTURE 06-12]** 진단 설정 → `images/06-12-agw-diagnostics.png`

<details>
<summary>⌨️ CLI 따라잡기</summary>

```bash
source ~/hfn-lab.env
APP_FQDN=$(az containerapp show -g $RG -n $APP --query properties.configuration.ingress.fqdn -o tsv)

az network application-gateway waf-policy create -g $RG -n $WAF_POLICY -l $LOCATION \
  --type Microsoft_DefaultRuleSet --version 2.1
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
  --logs '[{"categoryGroup":"allLogs","enabled":true}]' \
  --metrics '[{"category":"AllMetrics","enabled":true}]'

az network application-gateway show-backend-health -g $RG -n $AGW \
  --query "backendAddressPools[].backendHttpSettingsCollection[].servers[].{addr:address,health:health}" -o table
```

</details>

---

### 모듈 7. Auto Scale 구성 + 부하 테스트 (20분)

#### 7-1. HTTP Scale Rule 구성

1. `ca-signage-hub` → `애플리케이션` > `크기 조정 및 복제본`(Scale) → `편집 및 배포` → `크기 조정` 탭
   - 최소 복제본 **1** / 최대 복제본 **10**
   - 기존 기본 규칙을 지우거나 수정한 뒤 `+ 추가`
     - 규칙 이름 `http-rule`, 유형 **HTTP 크기 조정**, 동시 요청 **10**
2. `만들기`를 클릭해서 새 리비전을 배포합니다.

> 📸 **[CAPTURE 07-01]** 크기 조정 규칙 → `images/07-01-aca-scale-rule.png`

> 🗣️ **설명**
> - Container Apps는 **KEDA** 기반으로 확장합니다. HTTP 규칙은 replica 한 개당 동시 요청 수를 기준으로 replica 수를 정합니다(예: 동시 50 → 약 5 replica).
> - 최소 0으로 두면 유휴 시간 비용이 없어지지만 Cold Start가 생깁니다. 사이니지 단말처럼 항상 요청이 있는 서비스는 **최소 1 이상**을 권장합니다.
> - Scale-in은 부하가 끝나고 일정 시간(기본 약 5분)이 지나야 시작됩니다.
> - (AWS 비교) ECS Service Auto Scaling의 Target Tracking(ALBRequestCountPerTarget)과 비슷합니다.

#### 7-2. Azure Load Testing 리소스 생성 (모듈 6 대기 시간에 미리 진행)

1. 검색창에서 `Azure Load Testing` → `만들기`를 클릭합니다.
   - 리소스 그룹 `rg-hfn-lab-userXX`, 이름 `lt-hfn-userXX`, 지역 **`Japan East`** (리허설: Korea Central 미지원)
2. `검토 + 만들기` → `만들기`

> 📸 **[CAPTURE 07-02]** Azure Load Testing 생성 → `images/07-02-alt-create.png`

#### 7-3. URL 기반 부하 테스트 실행

1. `lt-hfn-userXX` → `테스트` → `+ 만들기` → **`URL 기반 테스트 만들기`**(빠른 테스트)
   - 테스트 URL: `http://<AGW_IP>/api/playlist?screen=SCR-0001`
   - 가상 사용자: `50`
   - 테스트 기간: `3`분 / 램프업: `30`초
2. `테스트 실행`을 클릭합니다.

> 📸 **[CAPTURE 07-03]** URL 기반 테스트 설정 → `images/07-03-alt-quicktest.png`

#### 7-4. Scale-out 관찰

부하 테스트가 실행되는 동안 아래 3곳을 함께 봅니다.

1. **Container App → `모니터링` > `메트릭`**
   - 메트릭 `복제본 수(Replica Count)`, 집계 `최대` / 메트릭 `요청 수(Requests)` 추가
   - ✅ replica가 1 → 4~6개로 늘어나는지 확인
2. **Container App → `애플리케이션` > `리비전 및 복제본`**: 늘어난 복제본 목록
3. **브라우저 `http://<AGW_IP>/`를 여러 번 새로고침**: 하단 `Served by` 값이 바뀌는지 확인(여러 replica로 분산)
4. **Azure Load Testing 대시보드**: 응답 시간, 처리량, 오류율

> 📸 **[CAPTURE 07-04]** Replica Count 메트릭 증가 그래프 → `images/07-04-aca-replica-metric.png`
> 📸 **[CAPTURE 07-05]** 복제본 목록 → `images/07-05-aca-replicas.png`
> 📸 **[CAPTURE 07-06]** Load Testing 결과 대시보드 → `images/07-06-alt-result.png`
> 📸 **[CAPTURE 07-07]** (선택) AGW `현재 용량 단위` 메트릭 → `images/07-07-agw-capacity.png`

5. 부하 테스트가 끝나고 약 5분 뒤 replica가 **1로 줄어드는 것**(Scale-in)을 확인합니다(모듈 8을 진행하면서 확인).

<details>
<summary>⌨️ CLI 따라잡기 / Load Testing 대체 방법</summary>

```bash
source ~/hfn-lab.env
az containerapp update -g $RG -n $APP \
  --min-replicas 1 --max-replicas 10 \
  --scale-rule-name http-rule --scale-rule-type http --scale-rule-http-concurrency 10

AGW_IP=$(az network public-ip show -g $RG -n $AGW_PIP --query ipAddress -o tsv)

# (대체) Cloud Shell에서 50개 동시 요청 × 6000건
seq 1 6000 | xargs -P 50 -I{} curl -s -o /dev/null -w "%{http_code}\n" \
  "http://$AGW_IP/api/playlist?screen=SCR-0001" | sort | uniq -c

# 다른 Cloud Shell 탭에서 replica 수 관찰
watch -n 5 "az containerapp replica list -g $RG -n $APP --query 'length(@)' -o tsv"
```

</details>

---

### 모듈 8. WAF 보안 테스트 + 로그 분석 (15분)

#### 8-1. 공격 시나리오 테스트 (Cloud Shell)

```bash
source ~/hfn-lab.env
AGW_IP=$(az network public-ip show -g $RG -n $AGW_PIP --query ipAddress -o tsv)

# ① 정상 요청 → 200
curl -s -o /dev/null -w "정상        : %{http_code}\n" "http://$AGW_IP/api/campaigns?search=winter"

# ② SQL Injection → 403
curl -s -o /dev/null -w "SQLi        : %{http_code}\n" "http://$AGW_IP/api/campaigns?search=1%27%20OR%20%271%27%3D%271"

# ③ XSS → 403
curl -s -o /dev/null -w "XSS         : %{http_code}\n" "http://$AGW_IP/api/campaigns?search=%3Cscript%3Ealert(1)%3C%2Fscript%3E"

# ④ Path Traversal(LFI) → 403
curl -s -o /dev/null -w "LFI         : %{http_code}\n" --path-as-is "http://$AGW_IP/../../etc/passwd"

# ⑤ 사용자 지정 규칙: 악성 봇 User-Agent → 403
curl -s -o /dev/null -w "BadBot UA   : %{http_code}\n" -A "BadBot/1.0" "http://$AGW_IP/"
```

브라우저에서도 `http://<AGW_IP>/campaigns?search=' OR '1'='1`을 입력해서 **403 Forbidden** 화면을 확인합니다.

> 📸 **[CAPTURE 08-01]** Cloud Shell 테스트 결과(200/403) → `images/08-01-waf-curl.png`
> 📸 **[CAPTURE 08-02]** 브라우저 403 화면 → `images/08-02-waf-403-browser.png`

#### 8-2. Log Analytics에서 WAF 로그 분석

1. `log-hfn-userXX` → `로그` → KQL 모드로 아래 쿼리를 실행합니다(로그가 들어오기까지 2~5분 걸릴 수 있음).

```kusto
// WAF 차단/탐지 이벤트 (진단 설정 대상 테이블: 리소스별, 오탐성 920350 제외)
AGWFirewallLogs
| where TimeGenerated > ago(30m)
| where RuleId != "920350"
| project TimeGenerated, RequestUri, RuleId, Action, Message
| order by TimeGenerated desc
```

```kusto
// 규칙별 차단/탐지 건수
AGWFirewallLogs
| where TimeGenerated > ago(1h)
| where RuleId != "920350"
| summarize Count = count() by RuleId, Action, Message
| order by Count desc
```

```kusto
// AGW Access Log - 응답 코드 분포
AGWAccessLogs
| where TimeGenerated > ago(1h)
| summarize Count = count() by HttpStatus
| order by Count desc
```

```kusto
// Container Apps 시스템 로그 - Scale 이벤트
ContainerAppSystemLogs_CL
| where ContainerAppName_s == "ca-signage-hub"
| where TimeGenerated > ago(1h)
| project TimeGenerated, Reason_s, Log_s
| order by TimeGenerated desc
```

> 📸 **[CAPTURE 08-03]** WAF 로그 쿼리 결과 → `images/08-03-kql-waf.png`
> 📸 **[CAPTURE 08-04]** 규칙별 차단 건수 → `images/08-04-kql-waf-summary.png`
> 📸 **[CAPTURE 08-05]** Container Apps Scale 이벤트 → `images/08-05-kql-aca-scale.png`

#### 8-3. (선택) Detection ↔ Prevention 비교

1. WAF 정책 → `개요` → **`검색 모드로 전환`** 을 클릭합니다.
2. 8-1의 ② SQLi를 다시 실행합니다 → **200** (차단되지 않고 로그에만 `Matched`로 남음)
3. 앱이 **파라미터 바인딩**을 쓰기 때문에 실제 Injection은 일어나지 않고 검색 결과가 비어 있는 것을 확인합니다(**심층 방어**: WAF + 안전한 코드).
4. 모드를 다시 **방지(Prevention)** 로 바꿉니다.

> 🗣️ **운영 팁**: 처음 도입할 때는 Detection 모드로 1~2주 운영하면서 오탐(False Positive)을 분석하고 `제외(Exclusion)` 규칙을 정리한 뒤 Prevention으로 전환합니다.

> 📸 **[CAPTURE 08-06]** Detection 모드 로그(Matched) → `images/08-06-waf-detection.png`

---

### 모듈 9. 정리 & Q&A (10분)

#### 9-1. 최종 검증 체크리스트

| # | 검증 항목 | 기대 결과 | 확인 |
| --- | --- | --- | --- |
| 1 | ACR 리포지토리 | `hfn-signage-hub:1.0` 존재 | ☐ |
| 2 | Key Vault Secret `pg-password` | Container App이 Key Vault 참조로 읽고 DB 연결 성공 | ☐ |
| 3 | `http://<AGW_IP>/` 접속 | 대시보드 + `via Application Gateway` 표시 | ☐ |
| 4 | 노트북에서 Container App URL 직접 접속 | 차단(public network access disabled) | ☐ |
| 5 | Cloud Shell에서 PostgreSQL 직접 접속 | 실패(Public access Disabled) | ☐ |
| 6 | `/api/info`의 DB 확인 IP | `10.10.10.x` (Private Endpoint) | ☐ |
| 7 | AGW 백 엔드 상태 | 정상 | ☐ |
| 8 | 부하 테스트 중 Replica 수 | 1 → 여러 개로 증가 | ☐ |
| 9 | 부하 종료 후 Replica 수 | 1로 감소 | ☐ |
| 10 | SQLi / XSS / LFI / BadBot 요청 | 403 | ☐ |
| 11 | Log Analytics WAF 로그 | 차단 이벤트 확인 | ☐ |

#### 9-2. 리소스 정리

- 실습 구독은 MS가 일괄 회수합니다. 개인 구독으로 다시 실습했다면 아래 명령으로 삭제합니다.

```bash
az group delete --name $RG --yes --no-wait
# Key Vault는 삭제 후에도 보존 기간(7일) 동안 이름이 예약됨 → 같은 이름을 다시 쓰려면 영구 삭제
az keyvault purge --name $KV
```

#### 9-3. 운영 환경 확장 포인트 (Q&A용)

| 주제 | 실습 구성 | 운영 권장 |
| --- | --- | --- |
| 리스너 | HTTP 80 | HTTPS 443 + Key Vault 인증서, HTTP→HTTPS 리디렉션 |
| DB 인증 | 암호 + Key Vault 참조 + Managed Identity | PostgreSQL Microsoft Entra 인증(Managed Identity)으로 암호 자체 제거 |
| 이미지 | ACR Basic(공용 엔드포인트) | ACR Premium + Private Endpoint, 이미지 취약점 검사(Defender for Containers), CI/CD 파이프라인 빌드 |
| Key Vault | 공용 엔드포인트 + RBAC | Private Endpoint + 방화벽, 제거 보호 사용 |
| 가용성 | 단일 영역 / HA 사용 안 함 | AGW·ACA 영역 중복, PostgreSQL 영역 중복 HA |
| 네트워크 | 단일 VNet | Hub-Spoke + Azure Firewall(Egress 제어), NSG/UDR |
| WAF | DRS + Custom Rule 1개 | Bot Manager 규칙 집합, Rate Limit 규칙, Geo 필터, Exclusion 조정 |
| 다중 Account | RG 단위 분리 | 관리 그룹 + 구독 분리(Landing Zone), Azure Policy, PIM |
| IaC | Portal 실습 | Bicep/Terraform + GitHub Actions |

---

## 7. 트러블슈팅

| 증상 | 원인 | 조치 |
| --- | --- | --- |
| Container Apps 환경 생성 실패: 서브넷 관련 오류 | 서브넷 위임 누락, 크기 부족, 다른 리소스가 사용 중 | `snet-aca`가 `Microsoft.App/environments`로 위임되었는지, 비어 있는지 확인 |
| 로그 스트림: `could not translate host name` | PG Private DNS Zone이 VNet에 링크되지 않음, PE DNS 영역 그룹 누락 | `privatelink.postgres.database.azure.com` 가상 네트워크 링크와 A 레코드 확인 |
| 로그 스트림: `password authentication failed` | Key Vault Secret 값 오류, `PGUSER` 오타 | Key Vault에서 `pg-password` 새 버전 저장 → 리비전 다시 시작 |
| 로그 스트림: 연결 시간 초과 | PE 연결 대기 상태, PE를 만들기 전에 Public access를 차단함 | PG `네트워킹`에서 PE 연결 상태가 `승인됨`인지 확인 |
| AGW 백 엔드 상태: `확인할 수 없음` / DNS 오류 / 연결 실패 | ACA 환경 Private Endpoint 누락, `privatelink.koreacentral.azurecontainerapps.io` 영역이 VNet에 링크되지 않음 | 모듈 5-2~5-3 재확인(PE `DNS 구성`에 10.10.10.x, 영역 가상 네트워크 링크) |
| 모듈 5 이후에도 앱 URL이 인터넷에서 열림 | 환경 공용 네트워크 액세스가 아직 `사용` | 환경 `네트워킹`에서 `사용 안 함` 저장 여부 확인 |
| AGW 백 엔드 상태 비정상 + 브라우저 502 | 호스트 이름 재정의 안 됨, 프로토콜/포트 오류 | 백 엔드 설정 HTTPS 443 + `백 엔드 대상에서 호스트 이름 선택`, 프로브 `백 엔드 설정에서 호스트 이름 선택` |
| 브라우저 404 (Container Apps 404 페이지) | Host 헤더가 앱 FQDN이 아님 | 위와 같음 |
| AGW 생성 실패: 서브넷 오류 | `snet-agw`에 다른 리소스가 있음, NSG 규칙 문제 | AGW 전용 서브넷 사용. NSG를 붙였다면 `GatewayManager` → 65200-65535 인바운드 허용 |
| Scale-out이 일어나지 않음 | 최대 복제본 1, 규칙 미적용 리비전, 부하 부족 | 활성 리비전의 Scale 설정 확인, 가상 사용자 수 늘리기 |
| Replica가 줄지 않음 | Scale-in 대기 시간 | 부하 종료 후 약 5분 이상 기다림 |
| KQL 결과 없음 | 로그 수집 지연, 대상 테이블 차이 | 2~5분 기다림. `리소스별` 테이블을 선택했다면 `AGWFirewallLogs`, `AGWAccessLogs` 테이블 조회 |
| 리소스 생성 거부(Policy) | 실습 구독의 Azure Policy | 강사에게 문의(허용 SKU·리전 확인) |
| `az acr build` 실패(`TasksOperationsNotAllowed` 등) | 구독 유형에서 ACR Tasks 제한 | 강사 공지 이미지를 `az acr import`로 가져오기 |
| 리비전 프로비저닝 실패: 이미지 Pull `unauthorized` | Managed Identity에 `AcrPull` 없음, 역할 반영 지연, ID가 앱에 연결되지 않음 | ACR `액세스 제어(IAM)` 확인, 1~2분 뒤 재배포, 앱 `보안` > `ID`에서 `id-hfn-userXX` 확인 |
| Key Vault에서 Secret 만들 때 `권한 없음` | 본인에게 `Key Vault Secrets Officer` 없음(RBAC 데이터 평면) | 3-6 역할 할당 후 1~2분 기다린 뒤 다시 시도 |
| 역할 할당 메뉴가 비활성/실패 | 참가자에게 `역할 기반 액세스 제어 관리자` 없음 | 강사가 RG 범위로 추가 할당 |
| Key Vault 참조 비밀 오류 / 리비전 실패 | Managed Identity에 `Key Vault Secrets User` 없음, 비밀 URL 오타 | Key Vault IAM과 URL(`https://<kv>.vault.azure.net/secrets/pg-password`) 확인 |

---

## 8. 화면 캡처 목록 (리허설 체크리스트)

| ID | 모듈 | 화면 | 파일 이름 |
| --- | --- | --- | --- |
| 00-01 | 개요 | 최종 아키텍처 다이어그램 | `00-01-architecture.png` |
| 00-02 | 0 | Portal 홈 | `00-02-portal-home.png` |
| 00-03 | 0 | RG 내 액세스 보기 | `00-03-rbac-my-access.png` |
| 00-04 | 0 | Cloud Shell 변수 | `00-04-cloudshell-env.png` |
| 00-05 | 0 | git clone 결과 | `00-05-git-clone.png` |
| 01-01 | 1 | VNet 기본 사항 | `01-01-vnet-basics.png` |
| 01-02 | 1 | snet-aca 위임 | `01-02-subnet-aca-delegation.png` |
| 01-03 | 1 | 서브넷 목록 | `01-03-subnets.png` |
| 02-01 | 2 | PG 기본 사항 | `02-01-pg-basics.png` |
| 02-02 | 2 | PG 네트워킹 | `02-02-pg-networking.png` |
| 02-03 | 2 | PE 추가 | `02-03-pg-add-pe.png` |
| 02-04 | 2 | 데이터베이스 | `02-04-pg-database.png` |
| 02-05 | 2 | 공용 액세스 해제 | `02-05-pg-public-disabled.png` |
| 02-06 | 2 | PE DNS 구성 | `02-06-pe-dns-config.png` |
| 02-07 | 2 | Private DNS(PG) | `02-07-private-dns-pg.png` |
| 02-08 | 2 | 외부 접속 실패 | `02-08-pg-public-denied.png` |
| 03-01 | 3 | ACR 생성 | `03-01-acr-create.png` |
| 03-02 | 3 | az acr build 결과 | `03-02-acr-build.png` |
| 03-03 | 3 | ACR 리포지토리·태그 | `03-03-acr-repository.png` |
| 03-04 | 3 | 관리 ID 생성 | `03-04-uami-create.png` |
| 03-05 | 3 | ACR AcrPull 할당 | `03-05-acr-acrpull.png` |
| 03-06 | 3 | Key Vault 생성(RBAC) | `03-06-kv-create.png` |
| 03-07 | 3 | Key Vault 역할 할당 | `03-07-kv-rbac.png` |
| 03-08 | 3 | Key Vault Secret | `03-08-kv-secret.png` |
| 04-01 | 4 | Log Analytics | `04-01-law.png` |
| 04-02 | 4 | ACA 기본 사항 | `04-02-aca-basics.png` |
| 04-03 | 4 | 환경 네트워킹(공용/외부) | `04-03-aca-env-networking.png` |
| 04-04 | 4 | 컨테이너 탭(ACR, 관리 ID) | `04-04-aca-container.png` |
| 04-05 | 4 | 수신 탭 | `04-05-aca-ingress.png` |
| 04-06 | 4 | Key Vault 참조 비밀 | `04-06-aca-kv-secret.png` |
| 04-07 | 4 | 비밀 참조 환경 변수 | `04-07-aca-env-secretref.png` |
| 04-08 | 4 | 퍼블릭 URL 대시보드 | `04-08-app-public-dashboard.png` |
| 04-09 | 4 | 퍼블릭 /api/info | `04-09-app-public-info.png` |
| 04-10 | 4 | 로그 스트림 | `04-10-aca-logstream.png` |
| 04-11 | 4 | 리비전 및 복제본 | `04-11-aca-revisions.png` |
| 05-01 | 5 | 환경 공용 액세스 사용 안 함 | `05-01-aca-public-disabled.png` |
| 05-02 | 5 | PE(ACA) 리소스 탭 | `05-02-pe-aca-resource.png` |
| 05-03 | 5 | PE(ACA) DNS 탭 | `05-03-pe-aca-dns.png` |
| 05-04 | 5 | PE(ACA) DNS 구성 | `05-04-pe-aca-dns-config.png` |
| 05-05 | 5 | 브라우저 차단 메시지 | `05-05-aca-public-blocked.png` |
| 06-01 | 6 | AGW 기본 사항 | `06-01-agw-basics.png` |
| 06-02 | 6 | 백 엔드 풀 | `06-02-agw-backend-pool.png` |
| 06-03 | 6 | 수신기 | `06-03-agw-listener.png` |
| 06-04 | 6 | 백 엔드 설정 | `06-04-agw-backend-settings.png` |
| 06-05 | 6 | 상태 프로브 | `06-05-agw-probe.png` |
| 06-06 | 6 | 백 엔드 상태 | `06-06-agw-backend-health.png` |
| 06-07 | 6 | AGW 경유 대시보드 | `06-07-app-dashboard-agw.png` |
| 06-08 | 6 | AGW 경유 /api/info | `06-08-app-info-agw.png` |
| 06-09 | 6 | WAF 정책 설정 | `06-09-waf-policy-settings.png` |
| 06-10 | 6 | 관리형 규칙 | `06-10-waf-managed-rules.png` |
| 06-11 | 6 | 사용자 지정 규칙 | `06-11-waf-custom-rule.png` |
| 06-12 | 6 | 진단 설정 | `06-12-agw-diagnostics.png` |
| 07-01 | 7 | Scale 규칙 | `07-01-aca-scale-rule.png` |
| 07-02 | 7 | Load Testing 생성 | `07-02-alt-create.png` |
| 07-03 | 7 | URL 기반 테스트 | `07-03-alt-quicktest.png` |
| 07-04 | 7 | Replica Count 메트릭 | `07-04-aca-replica-metric.png` |
| 07-05 | 7 | 복제본 목록 | `07-05-aca-replicas.png` |
| 07-06 | 7 | Load Testing 결과 | `07-06-alt-result.png` |
| 07-07 | 7 | AGW 용량 단위 | `07-07-agw-capacity.png` |
| 08-01 | 8 | curl 결과 | `08-01-waf-curl.png` |
| 08-02 | 8 | 브라우저 403 | `08-02-waf-403-browser.png` |
| 08-03 | 8 | KQL WAF 로그 | `08-03-kql-waf.png` |
| 08-04 | 8 | KQL 규칙별 건수 | `08-04-kql-waf-summary.png` |
| 08-05 | 8 | KQL Scale 이벤트 | `08-05-kql-aca-scale.png` |
| 08-06 | 8 | Detection 모드 로그 | `08-06-waf-detection.png` |

---

## 9. 리포지토리 구성

```text
azure-modernize-app-workshop/
├── README.md                                   # 워크숍 소개, 목표, 아키텍처, 모듈 목록, 리허설 이슈
├── 0. 사전 준비/README.md + images/
├── 1. 네트워크 구성/README.md + images/
├── 2. PostgreSQL Private Endpoint 구성/README.md + images/
├── 3. ACR 이미지 업로드 및 Key Vault 구성/README.md + images/
├── 4. Container Apps 배포/README.md + images/
├── 5. Container Apps 비공개 전환/README.md + images/
├── 6. Application Gateway WAF v2 구성/README.md + images/
├── 7. Auto Scale 구성 및 부하 테스트/README.md + images/
├── 8. WAF 보안 테스트 및 로그 분석/README.md + images/
├── 9. 정리/README.md + images/
├── app/                                        # HFN Signage Hub (FastAPI) + Dockerfile
└── scenario.md                                 # 이 문서(강사용 마스터 시나리오)
```

**진행 상황**

1. ~~`app/` 데모 앱 코드 + Dockerfile 작성~~ (완료)
2. ~~리허설 환경에서 시나리오대로 진행하며 Portal 캡처~~ (완료, 리소스 유지)
3. ~~모듈별 README로 나누고 캡처 이미지 삽입~~ (완료)
4. (선택) `scripts/` 따라잡기 스크립트 정리

---

## 10. 참고 문서

- Application Gateway WAF v2: <https://learn.microsoft.com/azure/web-application-firewall/ag/ag-overview>
- Application Gateway 인프라(서브넷) 구성: <https://learn.microsoft.com/azure/application-gateway/configuration-infrastructure>
- Container Apps 네트워킹(VNet 통합, 공용 네트워크 액세스): <https://learn.microsoft.com/azure/container-apps/networking>
- Container Apps 환경 Private Endpoint: <https://learn.microsoft.com/azure/container-apps/how-to-use-private-endpoint>
- Container Apps Private Endpoint와 DNS: <https://learn.microsoft.com/azure/container-apps/private-endpoints-with-dns>
- Container Apps + Application Gateway: <https://learn.microsoft.com/azure/container-apps/waf-app-gateway>
- Container Apps 비밀 관리(Key Vault 참조): <https://learn.microsoft.com/azure/container-apps/manage-secrets>
- Container Apps Managed Identity로 이미지 Pull: <https://learn.microsoft.com/azure/container-apps/managed-identity-image-pull>
- ACR Tasks 빠른 빌드(`az acr build`): <https://learn.microsoft.com/azure/container-registry/container-registry-tutorial-quick-task>
- Key Vault RBAC: <https://learn.microsoft.com/azure/key-vault/general/rbac-guide>
- Container Apps 크기 조정 규칙: <https://learn.microsoft.com/azure/container-apps/scale-app>
- PostgreSQL 유연한 서버 Private Link: <https://learn.microsoft.com/azure/postgresql/flexible-server/concepts-networking-private-link>
- Azure Load Testing 빠른 시작(URL 기반 테스트): <https://learn.microsoft.com/azure/load-testing/quickstart-create-and-run-load-test>
- Azure for AWS Professionals: <https://learn.microsoft.com/azure/architecture/aws-professional/>
