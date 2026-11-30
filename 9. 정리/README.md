# 9. 정리 & Q&A

> ⏱ 10분 | 최종 아키텍처를 검증하고, 실습 리소스를 정리하며, 운영 환경 확장 포인트를 정리합니다.

## 9-1. 최종 리소스 확인

`rg-hfn-lab-userXX` → `개요` → `리소스` 탭에서 실습으로 만든 리소스를 확인합니다(리허설: 24개, 자동 생성된 NIC·DNS 영역·NSG 포함).

![리소스 그룹](images/09-01-rg-resources.png)

| 구분 | 리소스 |
| --- | --- |
| 네트워크 | `vnet-hfn-userXX`(snet-agw / snet-aca / snet-pe), Private DNS 영역 3개(`postgres`, `vaultcore`, `koreacentral.azurecontainerapps.io`) |
| 진입점 | `agw-hfn-userXX`(WAF V2), `wafp-hfn-userXX`, `pip-agw-hfn-userXX` |
| 앱 | `cae-hfn-userXX`(공용 액세스 사용 안 함 + `pe-cae-hfn-userXX`), `ca-signage-hub` |
| 데이터 | `pg-hfn-userXX-xxxxx`(공용 액세스 사용 안 함 + `pe-pg-hfn-userXX`) |
| 보안 | `kv-hfn-userXX-xxxxx`(+ `pe-kv-hfn-userXX`), `id-hfn-userXX` |
| 이미지 | `acrhfnuserXX<suffix>` |
| 관측/테스트 | `log-hfn-userXX`, `lt-hfn-userXX`(Japan East) |

## 9-2. 최종 검증 체크리스트

| # | 검증 항목 | 기대 결과 | 리허설 결과 |
| --- | --- | --- | --- |
| 1 | ACR 리포지토리 | `hfn-signage-hub:1.0` 존재 | ✅ (`1.0`, `1.1`) |
| 2 | Key Vault Secret `pg-password` | Container App이 Key Vault 참조로 읽고 DB 연결 성공 | ✅ |
| 3 | `http://<AGW_IP>/` 접속 | 대시보드 + `via Application Gateway` 표시 | ✅ |
| 4 | Container App URL 직접 접속 | 403 (public network access disabled) | ✅ |
| 5 | PostgreSQL 외부 직접 접속 | 실패 (공용 액세스 사용 안 함) | ✅ |
| 6 | `/api/info`의 DB IP | `10.10.10.x` (Private Endpoint) | ✅ `10.10.10.5` |
| 7 | AGW 백 엔드 상태 | Healthy | ✅ |
| 8 | 부하 테스트 중 복제본 수 | 1 → 여러 개 | ✅ 1 → 10 |
| 9 | 부하 종료 후 복제본 수 | 1로 감소 | ✅ 10 → 5 → 1 |
| 10 | SQLi / XSS / LFI / BadBot 요청 | 403 | ✅ |
| 11 | Log Analytics WAF 로그 | 차단 이벤트 확인 | ✅ 949110 / BlockBadBot `Blocked` |

Cloud Shell 한 번에 확인:

```bash
source ~/hfn-lab.env
echo "AGW     : $(curl -s -o /dev/null -w '%{http_code}' http://$AGW_IP/)"
echo "Direct  : $(curl -s -o /dev/null -w '%{http_code}' https://$APP_FQDN/healthz)"
curl -s http://$AGW_IP/api/info | jq '{via_app_gateway, db_resolved_ips, db_private}'
echo "SQLi    : $(curl -s -o /dev/null -w '%{http_code}' "http://$AGW_IP/api/campaigns?search=1%27%20OR%20%271%27%3D%271")"
az network application-gateway show-backend-health -g $RG -n $AGW \
  --query "backendAddressPools[].backendHttpSettingsCollection[].servers[].health" -o tsv
```

## 9-3. 리소스 정리

> ⚠️ 리허설 환경은 이후 데모를 위해 **리소스를 유지**했습니다. 실습 구독은 MS가 일괄 회수합니다. 개인 구독으로 다시 실습했다면 아래 명령으로 삭제합니다.

```bash
source ~/hfn-lab.env
az group delete --name $RG --yes --no-wait
# Key Vault는 삭제 후에도 보존 기간(7일) 동안 이름이 예약됩니다. 같은 이름을 다시 쓰려면 영구 삭제합니다.
az keyvault purge --name $KV
```

**리소스를 유지하면서 비용을 줄이려면**

```bash
source ~/hfn-lab.env
az network application-gateway stop -g $RG -n $AGW        # 다시 시작: start
az postgres flexible-server stop -g $RG -n $PG            # 최대 7일 후 자동 시작
az containerapp update -g $RG -n $APP --min-replicas 0    # 유휴 시 복제본 0
```

> ℹ️ 리허설 구독에서는 거버넌스 자동화가 자정(KST) 무렵 PostgreSQL과 AGW를 자동으로 중지했습니다. 다시 실습할 때는 먼저 상태를 확인하고 `start` 합니다.

## 9-4. 운영 환경 확장 포인트 (Q&A용)

| 주제 | 실습 구성 | 운영 권장 |
| --- | --- | --- |
| 리스너 | HTTP 80, IP로 접속 | 사용자 지정 도메인 + HTTPS 443(Key Vault 인증서), HTTP→HTTPS 리디렉션 |
| DB 인증 | 암호 + Key Vault 참조 + Managed Identity | PostgreSQL **Microsoft Entra 인증**(Managed Identity)으로 암호 자체 제거 |
| DB 연결 | 앱 연결 풀(`PG_POOL_MAX_SIZE`) + `max_connections` 조정 | **PgBouncer**(Flexible Server 내장) 사용, 확장 한도와 연결 수 함께 설계 |
| 이미지 | ACR Basic(공용 엔드포인트) | ACR Premium + Private Endpoint, Defender for Containers 취약점 검사, CI/CD 빌드 |
| Key Vault | Private Endpoint + RBAC | + 방화벽, 제거 보호 사용, 비밀 회전 자동화 |
| 가용성 | 단일 영역 / HA 사용 안 함 | AGW·ACA 영역 중복, PostgreSQL 영역 중복 HA |
| 네트워크 | 단일 VNet | Hub-Spoke + Azure Firewall(Egress 제어), NSG/UDR |
| WAF | DRS 2.2 + 사용자 지정 규칙 1개 | Bot Manager 규칙 집합, Rate Limit 규칙, Geo 필터, Exclusion 조정 |
| 다중 계정 | RG 단위 분리 | 관리 그룹 + 구독 분리(Landing Zone), Azure Policy, PIM |
| IaC | Portal 실습 | Bicep/Terraform + GitHub Actions |

---

⬅️ 이전: [8. WAF 보안 테스트 및 로그 분석](../8.%20WAF%20보안%20테스트%20및%20로그%20분석/README.md) | 🏠 [처음으로](../README.md)
