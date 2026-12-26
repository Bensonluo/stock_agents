#!/bin/bash
# Stock Agents 部署脚本 - 腾讯云 ECS
# 用法: ./deploy.sh [服务器IP]
# 示例: ./deploy.sh 124.220.28.49

set -euo pipefail

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# 服务器配置
SERVER_IP=${1:-"101.43.97.91"}
SERVER_USER="ubuntu"
SSH_KEY="${HOME}/.ssh/ssh_tencent.pem"
SERVER_DIR="/opt/stock_agents"
PROJECT_NAME="stock_agents"
DEPLOY_ID="$(date +%Y%m%d-%H%M%S)"

# SSH 命令前缀
SSH_CMD="ssh -i ${SSH_KEY} -o StrictHostKeyChecking=no ${SERVER_USER}@${SERVER_IP}"

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}Stock Agents 部署到腾讯云${NC}"
echo -e "${GREEN}========================================${NC}"
echo -e "服务器: ${SERVER_IP}"
echo -e "用户: ${SERVER_USER}"
echo -e "部署目录: ${SERVER_DIR}"
echo -e "发布编号: ${DEPLOY_ID}"
echo ""

# 检查密钥文件
if [ ! -f "$SSH_KEY" ]; then
    echo -e "${RED}错误: SSH 密钥文件不存在: $SSH_KEY${NC}"
    exit 1
fi

# 1. 检查必要文件
echo -e "${YELLOW}[1/6] 检查必要文件...${NC}"
# 获取脚本所在目录的父目录（项目根目录）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

if [ ! -f "$PROJECT_ROOT/.env" ]; then
    echo -e "${RED}错误: .env 文件不存在！${NC}"
    echo "请先创建 $PROJECT_ROOT/.env 文件（参考 .env.example）"
    exit 1
fi
echo -e "${GREEN}✓ 文件检查完成${NC}"

# Ship only the reviewed commit, never arbitrary ignored or untracked local files.
# Refuse a dirty tracked tree so the developer cannot mistake local changes for
# the version that will be deployed.
if ! git -C "$PROJECT_ROOT" diff --quiet HEAD --; then
    echo -e "${RED}错误: 已跟踪文件有未提交修改，请先提交或处理后再部署。${NC}" >&2
    exit 1
fi
DEPLOY_COMMIT=$(git -C "$PROJECT_ROOT" rev-parse HEAD)
SNAPSHOT_DIR=$(mktemp -d "${TMPDIR:-/tmp}/stock-agents-deploy.XXXXXXXX")
cleanup_snapshot() {
    echo "移至废纸篓的部署快照: ${SNAPSHOT_DIR}"
    trash "${SNAPSHOT_DIR}" || echo "请手动处理临时快照: ${SNAPSHOT_DIR}" >&2
}
trap cleanup_snapshot EXIT
git -C "$PROJECT_ROOT" archive "$DEPLOY_COMMIT" | tar -x -C "$SNAPSHOT_DIR"
echo "发布提交: ${DEPLOY_COMMIT}"

# 2. Build the committed frontend without copying local environment files.
echo -e "${YELLOW}[2/6] 构建前端...${NC}"
test -d "$PROJECT_ROOT/frontend/node_modules"
# Copy node_modules instead of linking it: Next.js file tracing follows a
# symlink to its real path and then fails to copy the traced files inside the
# snapshot's root. A clone on APFS costs no extra space and falls back to a copy.
cp -cR "$PROJECT_ROOT/frontend/node_modules" "$SNAPSHOT_DIR/frontend/node_modules"
cd "$SNAPSHOT_DIR/frontend"
npm run build
cd "$SNAPSHOT_DIR"
echo -e "${GREEN}✓ 前端构建完成${NC}"

# 3. 在服务器上创建目录和回滚点
echo -e "${YELLOW}[3/6] 准备服务器环境和回滚点...${NC}"
${SSH_CMD} "DEPLOY_ID=${DEPLOY_ID} bash -s" << 'ENDSSH'
set -euo pipefail
SERVER_DIR=/opt/stock_agents
RELEASE_DIR="/opt/stock_agents_releases/${DEPLOY_ID}"

sudo mkdir -p "${SERVER_DIR}"/{data,logs} "${RELEASE_DIR}"
sudo chown -R ubuntu:ubuntu "${SERVER_DIR}"

if [ -f "${SERVER_DIR}/.env" ]; then
    sudo tar -C "${SERVER_DIR}" \
        --exclude=.env --exclude=data --exclude=logs --exclude=.worktrees \
        -czf "${RELEASE_DIR}/source-before.tar.gz" .
fi

if sudo docker inspect stock_agent_api >/dev/null 2>&1; then
    api_image=$(sudo docker inspect stock_agent_api --format '{{.Image}}')
    sudo docker tag "${api_image}" "stock_agents-api:rollback-${DEPLOY_ID}"
fi
if sudo docker inspect stock_agent_frontend >/dev/null 2>&1; then
    frontend_image=$(sudo docker inspect stock_agent_frontend --format '{{.Image}}')
    sudo docker tag "${frontend_image}" "stock_agents-frontend:rollback-${DEPLOY_ID}"
fi

test -f "${SERVER_DIR}/.env"
ENDSSH
echo -e "${GREEN}✓ 服务器目录准备完成${NC}"

# 4. 上传文件到服务器
echo -e "${YELLOW}[4/6] 上传文件到服务器...${NC}"
# 排除不需要的文件(注意:.venv/.omc/.worktrees 等本地环境绝不进服务器)
# --delete:清除服务器上本地已删除的僵尸源码(2026-09-29 部署事故根因:
# 服务器残留迭代 53 已删除的旧组件,迭代 124 重写 SystemHealth 类型后
# 服务器端 tsc 报错而本地全绿)。
# rsync 语义:--exclude 匹配到的接收端文件同时免于删除(除非 --delete-excluded),
# 故 .env、data/、logs/ 等运行时状态整体受保护。data/ 必须整目录排除——
# 'data/*.db' 不匹配 checkpoints.db-wal/-shm 边车文件,--delete 会误删
# 运行中 SQLite 的 WAL(提交未 checkpoint 的事务丢失)。
# 🔴 锚定铁律(2026-09-30 第 5 次部署回滚教训):根级排除必须带前导 '/',
# 'data/'/'logs/' 不加锚会命中任意深度的同名目录——app/tools/data/(代码)
# 被整体冻结在服务器旧快照,fetcher 拆分模块与 consensus.py 从未上船,
# 新镜像 import 崩溃触发自动回滚。嵌套目录按需单列(如 frontend/logs)。
# Hidden local configuration and common runtime files are excluded at every
# depth. Next.js needs the tracked ESLint configuration for its build. These
# exclusions also protect existing remote files: inspect the remote build
# context separately for stale frontend environment files before deploying.
rsync -avz --delete -e "ssh -i ${SSH_KEY} -o StrictHostKeyChecking=no" \
    --include '/.dockerignore' \
    --include '/frontend/.dockerignore' \
    --include '/frontend/.eslintrc.json' \
    --exclude '/.env' \
    --exclude '/.env.*' \
    --exclude '.*' \
    --exclude '*.pem' \
    --exclude '*.key' \
    --exclude '*.p12' \
    --exclude '*.pfx' \
    --exclude '*.log' \
    --exclude '*.db' \
    --exclude '*.db-wal' \
    --exclude '*.db-shm' \
    --exclude '*.sqlite' \
    --exclude '*.sqlite-wal' \
    --exclude '*.sqlite-shm' \
    --exclude '*.sqlite3' \
    --exclude '*.sqlite3-wal' \
    --exclude '*.sqlite3-shm' \
    --exclude '*.swp' \
    --exclude '*.swo' \
    --exclude 'venv' \
    --exclude 'env' \
    --exclude 'node_modules' \
    --exclude '.git' \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    --exclude '.pytest_cache' \
    --exclude '.ruff_cache' \
    --exclude '.venv' \
    --exclude '.omc' \
    --exclude '.claude' \
    --exclude '.sisyphus' \
    --exclude '.worktrees' \
    --exclude '.coverage' \
    --exclude 'htmlcov' \
    --exclude 'tests' \
    --exclude 'docs' \
    --exclude 'frontend/node_modules' \
    --exclude 'frontend/.next' \
    --exclude 'frontend/.omc' \
    --exclude 'frontend/tsconfig.tsbuildinfo' \
    --exclude '/data/' \
    --exclude '/logs/' \
    --exclude 'frontend/logs' \
    --exclude '.idea' \
    --exclude '.DS_Store' \
    "$SNAPSHOT_DIR"/ ${SERVER_USER}@${SERVER_IP}:${SERVER_DIR}/
echo -e "${GREEN}✓ 文件上传完成${NC}"

# 发货完整性自检(rsync 后、build 前):本地与服务器代码树文件数必须一致。
# 2026-09-30 第 5 次部署事故的代价结构:排除规则错 → 服务器树静默冻结 →
# 构建出缺模块镜像 → 健康检查失败 → 自动回滚(~7 分钟)。把一致性校验放在
# build 之前,同一错误的代价降为「即刻中止 ~0 秒」。
# rsync --delete 后服务器树 = 本地树 − 排除项,故文件数只可能 server < local,
# 任何不一致都意味着排除规则回归(或服务器残留)。MANIFEST_PATTERN 镜像
# rsync 的未锚定排除模式(路径组件精确匹配),新增未锚定排除时同步维护。
MANIFEST_PATTERN='(^|/)(__pycache__|node_modules|\.git|\.pytest_cache|\.ruff_cache|\.venv|\.omc|\.claude|\.sisyphus|\.worktrees|htmlcov|tests|docs|\.idea)(/|$)|\.pyc$|(^|/)(\.DS_Store|\.coverage)$'
local_app=$(find "$SNAPSHOT_DIR/app" -type f | { grep -vE "$MANIFEST_PATTERN" || true; } | wc -l | tr -d ' ')
local_front=$(find "$SNAPSHOT_DIR/frontend/src" -type f | { grep -vE "$MANIFEST_PATTERN" || true; } | wc -l | tr -d ' ')
remote_counts="$(${SSH_CMD} "find '$SERVER_DIR/app' -type f | grep -vE '$MANIFEST_PATTERN' | wc -l; find '$SERVER_DIR/frontend/src' -type f | grep -vE '$MANIFEST_PATTERN' | wc -l")"
# 双行输出拍平成一行再 read(read 只读首行,多行 here-string 会丢第二行)
read -r remote_app remote_front <<< "$(printf '%s' "${remote_counts}" | tr '\n' ' ')"
echo "代码树文件数: 本地 app=${local_app} frontend/src=${local_front} | 服务器 app=${remote_app} frontend/src=${remote_front}"
if [ "$local_app" != "$remote_app" ] || [ "$local_front" != "$remote_front" ]; then
    echo -e "${RED}错误: 发货完整性自检失败——服务器代码树与本地不一致(参考 2026-09-30 未锚定 'data/' 冻结 app/tools/data 事故)。中止部署。${NC}" >&2
    exit 1
fi
echo -e "${GREEN}✓ 发货完整性自检通过${NC}"

# 5. 在服务器上构建和启动
echo -e "${YELLOW}[5/6] 在服务器上构建和启动...${NC}"
${SSH_CMD} "DEPLOY_ID=${DEPLOY_ID} bash -s" << 'ENDSSH'
set -euo pipefail
cd /opt/stock_agents

# 旧容器在镜像构建期间继续服务
sudo docker compose build

if sudo docker compose up -d --no-build --wait --wait-timeout 180; then
    echo "新版本健康检查通过"
else
    echo "新版本健康检查失败，开始回滚" >&2
    sudo docker tag "stock_agents-api:rollback-${DEPLOY_ID}" stock_agents-api:latest
    sudo docker tag "stock_agents-frontend:rollback-${DEPLOY_ID}" stock_agents-frontend:latest
    sudo docker compose up -d --no-build --force-recreate --wait --wait-timeout 180
    echo "已恢复上一版本" >&2
    exit 1
fi
ENDSSH
echo -e "${GREEN}✓ 服务启动完成${NC}"

# 6. 验证部署
echo -e "${YELLOW}[6/6] 验证部署...${NC}"
sleep 5

# 检查容器状态
${SSH_CMD} "sudo docker ps --filter 'name=stock_agent' --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'"

# 检查健康状态
echo ""
echo "检查服务健康状态:"
${SSH_CMD} "curl -fsS http://localhost:8001/api/health && echo"
${SSH_CMD} "curl -fsS http://localhost:8001/api/health/ready && echo"
${SSH_CMD} "curl -fsSI http://localhost:3002/stock | head"

echo ""
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}部署完成！${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo -e "服务已启动在:"
echo -e "  前端: localhost:3002"
echo -e "  后端: localhost:8001"
echo ""
echo -e "下一步: 配置 Nginx 反向代理"
echo -e "  运行: ./install-nginx.sh ${SERVER_IP}"
echo -e ""
echo -e "配置 Nginx 后访问:"
echo -e "  http://${SERVER_IP}/stock"
echo -e "  http://${SERVER_IP}/stock-api"
echo ""
