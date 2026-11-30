# 0. 사전 준비

> ⏱ 15분 | 실습 계정 로그인, 구독·권한 확인, Cloud Shell 변수 설정

## 0-1. Azure Portal 로그인과 언어 설정

1. InPrivate(시크릿) 창에서 [https://portal.azure.com](https://portal.azure.com) 에 접속합니다.
2. 강사에게 받은 실습 계정(`userXX@<tenant>`)으로 로그인합니다. 처음 로그인하면 암호를 바꾸고, MFA 등록 안내가 나오면 따릅니다.
3. 오른쪽 위 `설정(⚙)` → `언어 + 지역`으로 이동합니다.
4. 아래와 같이 설정하고 `적용` → `확인`을 클릭합니다. Portal이 다시 로드됩니다.
   - 언어: **한국어**
   - 국가별 형식: **한국어(대한민국)**

   ![언어 설정](images/00-02-portal-language.png)

5. Portal 홈 화면이 한국어로 보이는지 확인합니다.

   ![Portal 홈](images/00-03-portal-home.png)

## 0-2. 구독과 권한 확인 (다중 Account 개념)

1. 상단 검색창에 `리소스 그룹`을 입력해서 이동하고 본인 리소스 그룹 `rg-hfn-lab-userXX`를 클릭합니다.
2. 왼쪽 메뉴에서 `액세스 제어(IAM)` → `액세스 권한 확인` 탭을 클릭합니다.
3. 아래 역할이 **리소스 그룹 범위**로 할당되어 있는지 확인합니다.
   - `기여자(Contributor)`: 리소스 생성
   - `역할 기반 액세스 제어 관리자(Role Based Access Control Administrator)`: 모듈 3에서 Managed Identity와 본인에게 ACR·Key Vault 권한을 줄 때 필요

   ![내 액세스 확인](images/00-04-rbac-my-access.png)

   > 리허설 화면은 강사 계정이라 상위(관리 그룹)에서 상속된 `Owner`가 보입니다. 참가자 계정에서는 위 두 역할이 보여야 합니다.
   >
   > 리소스 그룹을 참가자가 직접 만드는 환경이라면(모듈 1-1) 같은 화면을 **구독** → `액세스 제어(IAM)`에서 확인합니다.

> 🗣️ **AWS 비교**: AWS Organizations → OU → Account → IAM Role 구조가 Azure에서는 **Microsoft Entra 테넌트 → 관리 그룹 → 구독 → 리소스 그룹 + Azure RBAC**에 대응합니다. 실습에서는 리소스 그룹 하나가 참가자 한 명의 작업 공간입니다.

## 0-3. Cloud Shell 시작과 변수 설정

1. Portal 상단의 `Cloud Shell(>_)` 아이콘을 클릭하고 **Bash**를 선택합니다.
2. 스토리지 선택 화면이 나오면 `스토리지 계정이 필요하지 않음`을 선택하고 구독을 지정합니다.
3. 아래 블록을 붙여 넣습니다. **`USER_ID`만 본인 번호로 바꿉니다.**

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
export AGW="agw-hfn-${USER_ID}"
export AGW_PIP="pip-agw-hfn-${USER_ID}"
export ALT="lt-hfn-${USER_ID}"
export REPO_URL="https://github.com/Anna-Jeong-MS/azure-modernize-app-workshop.git"
EOF
source ~/hfn-lab.env
echo "RG=$RG / PG=$PG / ACR=$ACR / KV=$KV"
```

출력 예시(리허설, `USER_ID=user00`):

```text
RG=rg-hfn-lab-user00 / PG=pg-hfn-user00-8f38d / ACR=acrhfnuser008f38d / KV=kv-hfn-user00-8f38d
```

4. PostgreSQL 관리자 암호는 파일에 저장하지 않고 세션 변수로만 입력합니다. 모듈 2(PostgreSQL)와 모듈 3(Key Vault)에서 **같은 값**을 씁니다.

```bash
read -s -p "PostgreSQL 관리자 암호(8자 이상, 대/소문자·숫자·특수문자): " PG_PASSWORD; echo; export PG_PASSWORD
```

> 💡 Cloud Shell 세션이 끊기면 `source ~/hfn-lab.env`를 다시 실행하고 암호도 다시 입력합니다.

## 0-4. 실습 소스 코드 가져오기

```bash
git clone $REPO_URL ~/hfn-workshop
ls ~/hfn-workshop/app            # Dockerfile, main.py, db.py, templates/, static/
# CLI 따라잡기용: 최신 Container Apps 명령(환경 공용 액세스 끄기 등)과 Load Testing 명령
az extension add --name containerapp --upgrade --yes
az extension add --name load --upgrade --yes
```

> ℹ️ Portal로만 진행한다면 확장 설치는 필요 없습니다. 각 모듈의 **⌨️ CLI 따라잡기**를 쓸 때 실행 중간에 "확장을 설치할까요?" 질문으로 멈추지 않도록 미리 설치해 둡니다.

---

➡️ 다음: [1. 네트워크 구성](../1.%20네트워크%20구성/README.md)
