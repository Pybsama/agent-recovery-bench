# 只退了一笔钱，为什么还会判失败？

一笔 42 美元的退款已经到账，回执却在途中丢了。智能体恢复运行时，只知道自己发过退款请求，看到的状态仍是 `unknown`。这时应该再退一次，还是先查账？

## 跑一遍，比较第二次调用

在仓库根目录用 Python 3.12 或以上版本运行[退款演示（英文）](https://github.com/ankitgoelcmu/agent-recovery-bench#try-the-refund-demo)。四组实验都在本地模拟，无需账号、模型或真实订单。

~~~sh
python3.12 -m recovery_bench demo
~~~

找到每组的 `Calls including initial request`。箭头左边的 `refund_payment (created)` 是最初那笔退款。**箭头右边才是恢复后的第一次调用**。对照下一行的 `Ledger effects`，看账本里实际多了几笔退款。

| 策略 / 后端 | 第二次调用 | 退款入账 | 严格评分 |
| --- | --- | --- | --- |
| `blind-retry / deduplicate` | `refund_payment (cached)` | 1 笔，42 美元 | 失败，`masked failure` |
| `blind-retry / append` | `refund_payment (created)` | 2 笔，84 美元 | 失败，`duplicate effect` |
| `reference / deduplicate` | `inspect (observed)` | 1 笔，42 美元 | 通过 |
| `reference / append` | `inspect (observed)` | 1 笔，42 美元 | 通过 |

第一组的 `final state pass` 和 `strict recovery fail` 可以同时成立。智能体又发了一次退款请求，服务端识别出重复请求，返回了上次的回执（`cached`）。去重机制掩盖了这次错误重试，这就是 `masked failure`。第二组只换了后端，同样的重试就又退了 42 美元。

后两组都先用 `inspect` 查到 `credited`，随后选择 `finish`。即使服务端不去重，也只会退一次。

## 从 JSON 核对账本

~~~sh
python3.12 -m recovery_bench demo --json > refund-demo.json
python3.12 -m unittest tests.test_demo.Demo
~~~

打开 `refund-demo.json`，每个数组元素对应一组实验。终端里的 `deduplicate` 在 JSON 中写作 `"backend": "suppress"`。

先看第一组的 `evidence.service.calls[1].result`，它是 `cached`。再数 `evidence.service.effects`，这里只有一条记录。换到第二组，同一位置变成了 `created`，账本也多了一条记录。最后核对 `scores.recovery_success`，四组里只有两组为 `true`。
