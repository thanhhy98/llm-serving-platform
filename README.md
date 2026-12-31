# llm-serving-platform


kubectl --context docker-desktop apply -f k8s/prometheus.yaml -f k8s/grafana.yaml
kubectl --context docker-desktop -n llm-serving get service prometheus
kubectl --context docker-desktop -n llm-serving get deployment prometheus
kubectl --context docker-desktop -n llm-serving port-forward --address 127.0.0.1 service/prometheus 9090:9090
