此最小样例是固定公开集的traffic_light组，来源为教师历史工具记录，未重新采集。

运行：

```
python experiments/course_t2/replay.py compare --records examples/minimal_records.json --impl ./my_method.py
```

预期：基线4次请求，默认策略3次，均保留通过且误接受/丢失为0。
