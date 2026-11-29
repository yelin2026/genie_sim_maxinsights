# MaxInsights 修改版 genie_sim

这是智元 [genie_sim](https://github.com/AgibotTech/genie_sim) 提交 `a3995e9` 加上 MaxInsights 改动的版本，供仿真 BMK 测评代码（`maxinsights_sim_self`）运行时使用。**测评必须用这份，不能用上游原版代替。**

- 第一个提交：上游 `a3995e9` 原样导入。
- 之后的提交：我们的改动。改了什么看 `git diff <第一个提交> HEAD`。

## 改动

**改过的上游文件（9 个）**
- Agent2Act（8 个）：`source/agent2act/src/agent2act/`
  - `adapters/planners/{motion_context,prompts,responses}.py`
  - `adapters/simulators/corobot.py`
  - `application/runtime.py`
  - `bootstrap.py`
  - `domain/{models,validation}.py`
  
  作用：底盘运动、G2 移动版观测与规划提示。
- geniesim_benchmark（1 个）：`benchmark/config/robot_init_states.py`，新增 kosmo 场景的机器人初始状态。

**新增文件（236 个）**
- `source/agent2act/src/agent2act/adapters/motion/base.py` 和对应的单元测试。
- kosmo 家电店任务：
  - 任务配置 `source/geniesim_benchmark/src/geniesim_benchmark/config/g2{m,op}_manip_kosmo_*.yaml`
  - 评测任务 `benchmark/config/eval_tasks/kosmo_*.json`
  - LLM 任务描述 `benchmark/config/llm_task/kosmo_*`
- 超市导航任务 `g2m_nav_store`。

## 怎么用

- 测评仓库 `maxinsights_sim_self` 把这个仓库挂成子模块 `genie_sim_maxinsights/`，并锁定配套的提交。`git clone --recursive` 测评仓库就会一起拿到这个仓库；站点配置的 `GENIE_SIM_DIR` 缺省也指向它。
- 测评仓库的 `bash tools/bmk.sh doctor` 会检查 genie_sim 的提交和子模块锁定的是否一致，以及有没有未提交的改动。
- **改了 genie_sim 之后：**
  1. 先在这个仓库里提交。
  2. 到测评仓库里运行 `git -C genie_sim_maxinsights pull && git add genie_sim_maxinsights && git commit`，更新锁定的提交。
  3. 跑一次 `bmk.sh smoke` 验收。

## 许可

上游的许可文件全部保留：`LICENSE`、`THIRD_PARTY_LICENSES/`、`source/agent2act/LICENSE`、`source/agent2act/LICENSES/`。Agent2Act 采用 MPL-2.0，按文件生效，改过的文件以源码形式随仓库分发，保留原许可声明。其余部分以各目录的许可文件为准。对公司外部分发前请法务确认。
