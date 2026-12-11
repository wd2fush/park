# 智慧停车管理系统

基于 Django 的停车场管理系统，覆盖车牌识别进出场、计费结算、月卡管理、台账与运营看板。车牌识别使用 HyperLPR3 + ONNX Runtime 在本地 CPU 推理，模型权重随仓库提供，可离线运行。

## 功能概览

- **进场抓拍识别**：摄像头抓拍或上传图片，自动识别车牌并写入进场记录；识别置信度低于阈值时转人工确认
- **出场结算放行**：按计费规则自动计算停车费，支持补录入场时间、无入场记录转异常台账
- **车辆档案**：车牌、车主、手机号、车型、照片与备注的增删改查，车牌格式实时校验、重复建档拦截
- **月卡管理**：办卡、续费、Excel 批量导入与模板下载，区间重叠校验
- **台账管理**：停车记录、异常台账（无入场记录、重复入场、超时未出场、识别低置信、车位已满）、操作日志
- **数据看板**：车位占用、今日进出场、收入趋势等图表
- **权限与登录**：管理员 / 收费员 / 普通用户三种角色，登录验证码，全局登录校验中间件

## 技术栈

| 组件 | 版本 / 说明 |
| --- | --- |
| Python | 3.12 |
| Django | 4.2.16 |
| 数据库 | MySQL（PyMySQL 驱动，utf8mb4） |
| 车牌识别 | hyperlpr3 0.1.3 + onnxruntime 1.31.1（CPU） |
| 图像处理 | OpenCV 4.13、Pillow 11.2 |
| 导出 / 导入 | openpyxl 3.1 |
| 前端 | Bootstrap 5 + 原生 JS + ECharts（均本地静态资源） |

## 快速开始

```bash
# 1. 创建并激活虚拟环境
python -m venv .venv
.venv\Scripts\activate

# 2. 安装依赖
pip install -r requirements.txt

# 3. 配置数据库（默认 MySQL：127.0.0.1:3306 / smart_parking / root / 123456）
#    如需修改请编辑 smartparking/settings.py 的 DATABASES
CREATE DATABASE smart_parking DEFAULT CHARSET utf8mb4;

# 4. 建表并初始化演示数据
python manage.py migrate
python manage.py init_demo

# 5. 启动
python manage.py runserver 8000
```

访问 http://127.0.0.1:8000/ ，演示账号：

| 账号 | 密码 | 角色 |
| --- | --- | --- |
| admin | 123456 | 管理员 |
| cashier | 123456 | 收费员 |

`init_demo` 为幂等命令，可重复执行，会写入 8 辆演示车辆、月卡与历史停车记录。

## 车牌识别说明

识别封装在 `utils/plate.py`，对外只暴露 `recognize(image_bytes)`，返回车牌号、置信度、检测框与耗时。

- 检测模型 `y5fu_320x_sim.onnx`，整图缩放到 320×320 推理，四点透视裁出车牌
- 识别模型 `rpv3_mdict_160_r3.onnx`，裁片归一化到 48×160 做 CTC 解码
- 权重位于 `models/.hyperlpr3/20230229/onnx/`，通过 `HOMEPATH` 重定向到项目内目录，避免首次运行联网下载
- 置信度阈值 `PLATE_CONFIDENCE_THRESHOLD = 0.75`，低于该值需人工确认后才落库

**测试图**：`test-data/plate_blue_jingA12345.png` 为仿实拍样本（蓝底白字 京A·12345），实测识别结果 `京A12345`，置信度约 0.999。

注意：检测模型按真实车辆照片训练，输入需保留车身与背景上下文。将车牌裁片贴满整幅画面会导致检测不到车牌，属于分布外输入。

## 目录结构

```
smartparking/        Django 配置（settings、根路由）
parking/             业务应用
  views/             视图：认证、看板、出入口、台账、车辆与月卡、配置
  models.py          车辆、停车记录、月卡、计费规则、异常、操作日志
  forms.py           ModelForm 校验
  services.py        进出场、结算、异常判定等业务逻辑
  middleware.py      全局登录校验
utils/               车牌识别、计费计算、Ajax 响应封装
templates/           页面与表格局部模板
static/              Bootstrap、ECharts、样式与脚本
models/              HyperLPR3 ONNX 权重
test-data/           识别测试样本
media/               运行时抓拍图（不入库）
```

## 主要接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/vehicles/` | 车辆档案列表（支持 `partial=1` 返回表格片段） |
| POST | `/vehicles/save/` | 新增 / 编辑车辆 |
| POST | `/vehicles/delete/` | 删除车辆（在场车辆禁止删除） |
| GET | `/api/plate/validate/` | 车牌格式与建档状态校验 |
| POST | `/gate/api/entry/` | 进场识别与入场登记 |
| POST | `/gate/api/exit/` | 出场结算 |
| POST | `/cards/save/` | 新增 / 编辑月卡 |
| POST | `/cards/import/` | Excel 批量导入月卡 |
| GET | `/records/export/` | 导出停车记录 |

接口统一返回 `{"status", "data", "error", "errors"}` 结构。
