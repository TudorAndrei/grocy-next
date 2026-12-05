FROM ubuntu:24.04 AS build
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
ARG NSH_VERSION=0.8.1
RUN case "$(uname -m)" in \
        x86_64) arch=x86_64; sum=3c75ac3c33a3e1b589a920e7c13899b412e403387e4882f9ebca5d73a144b076 ;; \
        aarch64) arch=arm64; sum=abce29ca4316c14785978327860d378a9e44701bb3c91d1468073841166ba63e ;; \
        *) echo "No NSH release for $(uname -m)" >&2; exit 1 ;; \
    esac \
    && curl -fsSL "https://github.com/longbridge/nsh/releases/download/v${NSH_VERSION}/nsh-linux-${arch}.tar.gz" -o /tmp/nsh.tar.gz \
    && echo "${sum}  /tmp/nsh.tar.gz" | sha256sum -c - \
    && tar xzf /tmp/nsh.tar.gz -C /opt && rm /tmp/nsh.tar.gz \
    && /opt/nsh/bin/nsh component add web
WORKDIR /app
COPY . .
RUN /opt/nsh/bin/nsh check . && /opt/nsh/bin/nsh package . --target web -o /out

FROM nginx:stable-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build ["/out/Grocy Next/", "/usr/share/nginx/html/"]
EXPOSE 80
