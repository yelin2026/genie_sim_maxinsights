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

1. clone 这个仓库，把测评代码站点配置里的 `GENIE_SIM_DIR` 指到它。
2. 仓库按测评代码 `configs/genie_sim.ref` 里记的提交检出。
3. `bash tools/bmk.sh doctor` 会检查提交是否一致、有没有未提交的改动。

## 许可

上游的许可文件全部保留：`LICENSE`、`THIRD_PARTY_LICENSES/`、`source/agent2act/LICENSE`、`source/agent2act/LICENSES/`。Agent2Act 采用 MPL-2.0，按文件生效，改过的文件以源码形式随仓库分发，保留原许可声明。其余部分以各目录的许可文件为准。对公司外部分发前请法务确认。
