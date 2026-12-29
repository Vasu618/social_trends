#!/bin/sh
set -eu
export LOG_DIR=/tmp/logs
export KAFKA_HEAP_OPTS="-Xms256m -Xmx512m"
cd /opt/kafka
mkdir -p "$LOG_DIR" /state/logs
cat >/tmp/current.properties <<'EOF'
process.roles=broker,controller
node.id=1
controller.quorum.bootstrap.servers=127.0.0.1:9093
listeners=PLAINTEXT://127.0.0.1:9092,CONTROLLER://127.0.0.1:9093
advertised.listeners=PLAINTEXT://127.0.0.1:9092
controller.listener.names=CONTROLLER
inter.broker.listener.name=PLAINTEXT
listener.security.protocol.map=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT
log.dirs=/state/logs
num.partitions=3
offsets.topic.replication.factor=1
transaction.state.log.replication.factor=1
transaction.state.log.min.isr=1
share.coordinator.state.topic.replication.factor=1
share.coordinator.state.topic.min.isr=1
auto.create.topics.enable=false
group.initial.rebalance.delay.ms=0
log.retention.hours=2
log.segment.ms=300000
EOF
if [ ! -f /state/logs/meta.properties ]; then
    bin/kafka-storage.sh format --standalone --cluster-id "$(bin/kafka-storage.sh random-uuid)" --config /tmp/current.properties
fi
exec bin/kafka-server-start.sh /tmp/current.properties
