# huaweicloudskillsdev

Huawei Cloud Agent Skills — npm sync experiment package.

[中文说明](README.zh-CN.md)

## Install

Requires Node.js >= 22.20 and the [`skills`](https://www.npmjs.com/package/skills) CLI.

```bash
npm i -D huaweicloudskillsdev
npx skills sync -y
```

`skills sync` discovers `skills/<name>/SKILL.md` in the package and links each
skill into `.agents/skills/` (and the agent directories you select).

## Install only some skills

```bash
# install a single skill
npx skills sync --include 'huaweicloudskillsdev#huawei-cloud-sync-smoke-test' -y

# install everything except one skill
npx skills sync --exclude 'huaweicloudskillsdev#huawei-cloud-sync-test-skill' -y

# target a specific agent
npx skills sync -a claude-code -y
```

## Update / remove

```bash
npx skills list
npx skills check
npx skills update
npx skills remove
```