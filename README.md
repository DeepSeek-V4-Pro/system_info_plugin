# 运行信息查询插件

通过 `/sys` 指令查询系统运行信息（操作系统、Python、CPU、内存、磁盘、进程）和平台配置，以转发消息返回，支持白名单控制。

## 使用方法

```
/sys    # 查询系统运行信息和平台配置
```

## 配置

编辑 `config.toml`：

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `plugin.enabled` | bool | `false` | 是否启用插件 |
| `plugin.config_version` | str | `"1.0.0"` | 配置版本号 |
| `whitelist.enabled` | bool | `false` | 是否启用白名单 |
| `whitelist.allowed_user` | str | `""` | 允许使用插件的用户 ID，留空且 enabled=true 则拒绝所有用户 |

## 返回信息

| 分类 | 内容 |
|------|------|
| 操作系统 | 系统、版本、架构、主机名（Windows 额外显示详细版本） |
| Python | 版本号、实现 |
| CPU | 逻辑核心数、物理核心数、使用率、处理器名称 |
| 内存 | 总内存、已用、可用 |
| 磁盘 | 总容量、已用、可用 |
| 进程 | Bot PID、内存占用 |
| 运行时间 | Bot 已运行时长 |
| 平台配置 | 平台类型、QQ 账号、昵称 |
| 聊天流 | 总聊天流数、群聊流数 |

## 依赖

- MaiBot 主程序 ≥ 1.0.0
- maibot-plugin-sdk ≥ 2.0.0
- `psutil`（可选，未安装时回退到系统 API 获取内存信息）

## 常见问题

**Q：提示无权限？**
检查 `whitelist.enabled` 是否为 `true`，若是则需在 `whitelist.allowed_user` 中填写你的用户 ID。

**Q：内存信息不显示？**
安装 `psutil` 可获得更准确的内存信息：`pip install psutil`。未安装时自动回退到 Windows API 或 Linux /proc/meminfo。
