# 3.6.5 测试版 · 我的与邮箱账号

[操作手册](../使用说明.md#365-我的与邮箱账号) · [部署与回归](../构建与资源.md#365-账号部署) · [界面](../../src/account_ui.py) · [接口](../../src/auth365.py) · [测试](../../tests/test_account365.py)

## 范围与选择

2026-12-28 确定先做线上身份验证，保留离线学习。对照 [Anki 的档案管理](https://github.com/ankitects/anki/blob/main/qt/aqt/main.py)、[Joplin 的档案设计](https://github.com/laurent22/joplin/blob/dev/readme/dev/spec/user_profile.md) 和 [GitHub Desktop 的授权流程](https://github.com/desktop/desktop/blob/development/docs/technical/oauth.md) 后，将学习库、放送部账号和其他服务的登录分开说明。参考交互，未引入这些项目的代码。

首版选用托管的 [Supabase Auth](https://github.com/supabase/auth)，不用运维独立的认证服务器。邮箱验证码免去应用保存密码和处理浏览器回调。备选 [PocketBase](https://github.com/pocketbase/pocketbase) 需要另行部署。现阶段未接入实际项目，不提供云同步、学习库隔离或权限控制。

## 行为与验收

| 场景 | 预期 |
| --- | --- |
| 未配置、配置错误 | 顶部「我的」仍可用，显示待接入或配置错误。登录和注册不可点，账号设置解释现状。打开页面不发认证请求。 |
| 登录或注册 | 用户核对弹窗中的目标域名后主动发送邮件。登录传 `create_user=false`，注册传 `true`。注册允许已有邮箱验证后进入原账号，不预先查询邮箱是否存在。 |
| 邮件验证 | 发送后有 60 秒客户端重发间隔。换邮箱清空旧验证码。取消后迟到的回复不能改变当前身份。验证码有效期和服务端限流由项目配置决定。 |
| 登录后 | 页面显示昵称与遮盖的邮箱。账号设置可保存 1 至 20 字昵称，成功响应后才更新。昵称仅用于展示，按普通文本显示。 |
| 退出或失效 | 立即清除本机登录态，请求服务端结束本次会话。网络失败时提示未确认。关闭程序仅丢弃本机凭据。凭据不写入学习库、设置或备份，不续期，访问令牌到期需重新登录。 |
| 原有学习 | 注册、登录、退出均不移动学习文件。课程、复习、AI 设置、B 站登录沿用各自原有范围。切换放送部账号仍可看到同一安装目录的学习资料。 |

## 通信边界

只用配置指定的托管项目 HTTPS 地址及 [公开接口](https://github.com/supabase/auth/blob/master/openapi.yaml)。请求在后台发出，界面只显示预设错误，不回显原始响应。取消或超时不能撤回服务端已收到的邮件请求或资料修改。

| 请求 | 客户端提交 |
| --- | --- |
| POST /auth/v1/otp | 邮箱和创建账号开关 |
| POST /auth/v1/verify | 同一邮箱、数字验证码、类型 email |
| PUT /auth/v1/user | 当前访问令牌和 `data.display_name` |
| POST /auth/v1/logout?scope=local | 当前访问令牌，退出本次会话 |

所有请求带项目公开密钥。账号功能不上传课程、字幕、学习记录、AI 密钥或 B 站资料。Supabase 和发信服务会处理必要的账号与投递信息。公开测试前应向测试者说明服务运营方、数据处理及账号删除联系方式。
