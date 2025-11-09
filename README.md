### Running Multiple Nodes Locally

Start three server processes (each binds its own REP/PUB pair):

```
LWW_SERVER_ADDR=tcp://*:6000 LWW_SERVER_PUB_ADDR=tcp://*:6001 python src/lww_server.py &
LWW_SERVER_ADDR=tcp://*:7000 LWW_SERVER_PUB_ADDR=tcp://*:7001 python src/lww_server.py &
LWW_SERVER_ADDR=tcp://*:8000 LWW_SERVER_PUB_ADDR=tcp://*:8001 python src/lww_server.py &
```

Then launch the client UI with env pointing to the cluster:

```
export DYN_NODES="tcp://127.0.0.1:6000|tcp://127.0.0.1:6001,tcp://127.0.0.1:7000|tcp://127.0.0.1:7001,tcp://127.0.0.1:8000|tcp://127.0.0.1:8001"
export DYN_N=3 DYN_R=2 DYN_W=2
python src/app.py
```

# SDLE Second Assignment

SDLE Second Assignment of group T07G08.

Group members:

1. &lt;André&gt; &lt;Rodrigues&gt; (&lt;up202108721@up.pt&gt;)
2. &lt;Diogo&gt; &lt;Faria&gt; (&lt;up202205201@up.pt&gt;)
3. &lt;António&gt; &lt;Pereira&gt; (&lt;up202205501@up.pt&gt;)
4. &lt;Lino&gt; &lt;Vaz&gt; (&lt;up202108696@up.pt&gt;)
