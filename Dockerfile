# create image and install dependencies
FROM ubuntu:26.04
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl jq \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*

COPY --chmod=755 zScan_v1.sh /usr/local/bin/zScan_v1.sh

WORKDIR /harness

ENTRYPOINT [ "/usr/local/bin/zScan_v1.sh" ]