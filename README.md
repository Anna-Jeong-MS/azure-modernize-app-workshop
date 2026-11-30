# 현대퓨처넷 Azure Hands-on Lab

## AGW WAF v2 (VNet Injection) + Azure Container Apps Auto Scale + PostgreSQL Private Endpoint

AWS 경험이 있는 엔지니어를 위한 **3시간 실습 워크숍**입니다. 디지털 사이니지 광고 플랫폼을 가정한 데모 앱 **HFN Signage Hub**를 Azure Container Apps에 배포하고, **Application Gateway WAF v2**를 유일한 공개 진입점으로 두고, 데이터베이스와 앱 모두 **Private Endpoint**로만 접근하도록 단계적으로 잠급니다.

> 모든 단계는 **실제 Azure Portal(한국어)** 에서 진행하며 캡처했습니다. 각 모듈에는 Portal 단계, 리허설에서 겪은 이슈와 해결 방법, 늦은 참가자를 위한 **⌨️ CLI 따라잡기**가 있습니다.

![데모 앱 – AGW 경유 대시보드](6.%20Application%20Gateway%20WAF%20v2%20구성/images/06-15-app-dashboard-agw.png)

## 🎯 실습 목표

- VNet과 용도별 서브넷 설계(AGW 전용, Container Apps 위임, Private Endpoint)
- **PostgreSQL 유연한 서버**를 **Private Endpoint**로만 접근하도록 구성
- 데모 앱 이미지를 **ACR**에 빌드하고, DB 암호를 **Key Vault**에 저장한 뒤 **Managed Identity**로 사용
- **Container Apps**를 VNet 통합 환경에 배포하고 **퍼블릭 URL로 먼저 동작 확인**
- 확인 후 Container Apps 환경의 **퍼블릭 접근을 끄고 Private Endpoint로 전환**
- **AGW WAF v2** → 환경 Private Endpoint → Container Apps로 이어지는 단일 진입점 구성
- **HTTP 동시 요청 기반 Auto Scale**과 **Azure Load Testing**으로 Scale-out 확인
- **WAF(DRS 2.2 + 사용자 지정 규칙)** 로 SQLi·XSS·LFI·악성 봇 차단과 **KQL 로그 분석**

## 🏗️ 아키텍처

```mermaid
flowchart LR
    client["광고주 포털 사용자<br/>사이니지 단말"] -->|HTTP 80| pip["Public IP"]
    alt["Azure Load Testing<br/>(Japan East)"] -.->|부하 생성| pip

    subgraph RG["rg-hfn-lab-userXX (Korea Central)"]
        subgraph VNET["vnet-hfn-userXX 10.10.0.0/16"]
            subgraph S1["snet-agw 10.10.1.0/24"]
                agw["Application Gateway WAF v2<br/>Autoscale 1-3<br/>WAF: DRS 2.2 + BlockBadBot"]
            end
            subgraph S2["snet-aca 10.10.2.0/23 (위임)"]
                env["Container Apps 환경<br/>공용 액세스 사용 안 함"]
                app["ca-signage-hub<br/>replica 1-10"]
            end
            subgraph S3["snet-pe 10.10.10.0/24"]
                pePg["PE PostgreSQL<br/>10.10.10.5"]
                peKv["PE Key Vault<br/>10.10.10.4"]
                peAca["PE Container Apps 환경<br/>10.10.10.6"]
            end
        end
        pg[("PostgreSQL 유연한 서버<br/>공용 액세스 사용 안 함")]
        acr["Container Registry"]
        kv["Key Vault<br/>pg-password"]
        mi["Managed Identity"]
        law["Log Analytics"]
    end

    pip --> agw
    agw -->|"HTTPS 443<br/>Host: 앱 FQDN"| peAca --> app
    app -->|"TCP 5432 TLS"| pePg --> pg
    app -.->|Key Vault 참조| peKv --> kv
    app -.-> mi
    env -.->|이미지 Pull| acr
    agw -.->|WAF/Access 로그| law
    env -.->|Console/System 로그| law
```

**구성 순서** – 처음부터 막지 않고, 동작을 먼저 확인한 뒤 단계적으로 잠급니다.

```mermaid
flowchart LR
    a["모듈 3<br/>ACR 이미지 빌드<br/>Key Vault 암호 저장"] --> b["모듈 4<br/>Container Apps 배포<br/>퍼블릭 URL로 확인"]
    b --> c["모듈 5<br/>퍼블릭 차단<br/>환경 Private Endpoint"]
    c --> d["모듈 6<br/>AGW WAF v2 연결<br/>AGW 경유로만 접근"]
```

## 📚 실습 모듈

| # | 모듈 | 시간 | 주요 내용 |
| --- | --- | --- | --- |
| 0 | [사전 준비](0.%20사전%20준비/README.md) | 15분 | Portal 언어, 구독·RBAC 확인, Cloud Shell 변수 |
| 1 | [네트워크 구성](1.%20네트워크%20구성/README.md) | 10분 | VNet + 서브넷 3개(AGW / ACA 위임 / PE) |
| 2 | [PostgreSQL Private Endpoint 구성](2.%20PostgreSQL%20Private%20Endpoint%20구성/README.md) | 20분 | 유연한 서버(공용 차단) + PE + Private DNS |
| 3 | [ACR 이미지 업로드 및 Key Vault 구성](3.%20ACR%20이미지%20업로드%20및%20Key%20Vault%20구성/README.md) | 20분 | `az acr build`, 관리 ID, AcrPull, Key Vault(RBAC + PE), 비밀 저장 |
| 4 | [Container Apps 배포](4.%20Container%20Apps%20배포/README.md) | 20분 | VNet 통합 환경, ACR 이미지, Key Vault 참조, 퍼블릭 URL 확인 |
| ☕ | 휴식 | 10분 | |
| 5 | [Container Apps 비공개 전환](5.%20Container%20Apps%20비공개%20전환/README.md) | 10분 | 공용 액세스 사용 안 함 + 환경 Private Endpoint |
| 6 | [Application Gateway WAF v2 구성](6.%20Application%20Gateway%20WAF%20v2%20구성/README.md) | 30분 | AGW, 호스트 이름 재정의, `/healthz` 프로브, 방지 모드, 사용자 지정 규칙, 진단 |
| 7 | [Auto Scale 구성 및 부하 테스트](7.%20Auto%20Scale%20구성%20및%20부하%20테스트/README.md) | 20분 | HTTP 크기 조정 규칙, Azure Load Testing, 1 → 10 복제본 |
| 8 | [WAF 보안 테스트 및 로그 분석](8.%20WAF%20보안%20테스트%20및%20로그%20분석/README.md) | 15분 | SQLi/XSS/LFI/BadBot 403, KQL(WAF·Access·Scale) |
| 9 | [정리](9.%20정리/README.md) | 10분 | 최종 체크리스트, 리소스 정리, 운영 확장 포인트 |

## 🔁 AWS ↔ Azure 매핑

| AWS | Azure | 모듈 |
| --- | --- | --- |
| VPC / Subnet / Security Group | VNet / Subnet / NSG | 1 |
| RDS for PostgreSQL | Azure Database for PostgreSQL 유연한 서버 | 2 |
| VPC Interface Endpoint (PrivateLink) | Private Endpoint (Private Link) | 2, 3, 5 |
| Route 53 Private Hosted Zone | Azure Private DNS Zone | 2, 3, 5 |
| ECR + CodeBuild | Azure Container Registry + ACR Tasks | 3 |
| Secrets Manager | Key Vault | 3, 4 |
| ECS Task IAM Role | Managed Identity + Azure RBAC | 3, 4 |
| ECS on Fargate / App Runner | Azure Container Apps | 4, 5, 7 |
| ALB + AWS WAF | Application Gateway WAF v2 + WAF 정책 | 6, 8 |
| ECS Service Auto Scaling | Container Apps Scale Rule (KEDA) | 7 |
| Distributed Load Testing on AWS | Azure Load Testing | 7 |
| CloudWatch Logs / Logs Insights | Log Analytics / KQL | 8 |

## 🧪 데모 앱: HFN Signage Hub

[`app/`](app) – Python 3.12 / FastAPI / psycopg 3 / Jinja2, 포트 `8000`

| 경로 | 설명 | 실습 활용 |
| --- | --- | --- |
| `/` | 대시보드(노출 수, 캠페인, 단말, 시간대별 차트) + 하단 상태 바 | `Served by`(복제본), `via Application Gateway`, DB IP(Private Endpoint) 확인 |
| `/campaigns?search=` | 캠페인 검색(파라미터 바인딩) | WAF SQLi/XSS 테스트 |
| `/healthz` | 프로세스 상태(DB 무관) | **AGW 상태 프로브** |
| `/readyz` | DB 연결 확인 | 배포 검증 |
| `/api/info` | 복제본, 클라이언트 IP, AGW 경유 여부, DB DNS 확인 IP | Private Endpoint·AGW 경로 검증 |
| `/api/playlist?screen=SCR-0001` | 단말 편성표 + 노출 로그 INSERT | **부하 테스트 대상** |

| 환경 변수 | 설명 |
| --- | --- |
| `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGSSLMODE` | PostgreSQL 연결 |
| `PGPASSWORD` | Key Vault 참조 비밀(`secretref:pg-password`) |
| `PG_POOL_MAX_SIZE` | 복제본당 DB 연결 풀 최대 크기(기본 `3`) |
| `SIMULATED_LATENCY_MS` | `/api/playlist` 처리 지연 흉내(기본 `100`) |
| `APP_VERSION` | 화면에 표시할 버전 |

## ⚠️ 리허설에서 확인한 주요 이슈

| 모듈 | 이슈 | 대응 |
| --- | --- | --- |
| 2 | PostgreSQL Burstable `B1ms`/`B2s`가 Korea Central에서 `SkuNotAvailable` | **`Standard_B2ats_v2`** 사용 |
| 3 | 거버넌스 정책이 Key Vault 공용 액세스를 강제로 `사용 안 함` | Key Vault **Private Endpoint** 추가, 비밀은 ARM(관리 평면)으로 저장 |
| 3 | 새 ACR 직후 첫 `az acr build`가 DNS 오류 | 1~2분 뒤 재실행 |
| 4 | 컨테이너 앱 마법사에서 사용자 할당 ID를 레지스트리 인증에 선택 불가 | 이미지는 `시스템 할당 ID (환경)`, UAMI는 배포 후 Key Vault 참조용으로 추가 |
| 5 | PE 마법사에서 리소스 그룹 검색 시 `ME_cae-...` 관리 RG가 먼저 선택됨 | `rg-hfn-lab-userXX`를 정확히 선택 |
| 6 | 거버넌스가 `snet-agw`에 NSG 자동 연결 → AGW 마법사 오류(65200~65535) | NSG에 `GatewayManager` 65200-65535, `Internet` 80/443 허용 규칙 추가 |
| 6 | 마법사가 만든 프로브 경로 `/`(DB 의존) | `/healthz`로 변경 |
| 6 | WAF 정책이 **검색 모드**로 생성 | 개요의 `방지 모드로 전환` |
| 6 | 야간에 거버넌스가 PostgreSQL·AGW 자동 중지 | 실습 전 상태 확인 후 `start` |
| 7 | 부하 시 503 대량 발생(DB 사용 가능 연결 10개 초과) | `max_connections` 50 + `PG_POOL_MAX_SIZE` 3 |
| 7 | Azure Load Testing이 Korea Central 미지원 | **Japan East** 사용 |

## 📄 참고

- 실습 마스터 시나리오(강사용): [scenario.md](scenario.md)
- [Application Gateway WAF v2](https://learn.microsoft.com/azure/web-application-firewall/ag/ag-overview)
- [Azure Container Apps 네트워킹 / Private Endpoint](https://learn.microsoft.com/azure/container-apps/networking)
- [Container Apps 크기 조정 규칙](https://learn.microsoft.com/azure/container-apps/scale-app)
- [PostgreSQL 유연한 서버 Private Link](https://learn.microsoft.com/azure/postgresql/flexible-server/concepts-networking-private-link)
- [Azure Load Testing](https://learn.microsoft.com/azure/load-testing/overview-what-is-azure-load-testing)
