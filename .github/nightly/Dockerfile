# Meilisearch's image by another name: the same programs, folder, user and way to start it. nightly.yml takes sic out of the archives it made.
FROM debian:12-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c AS tools
# Health checks ask with `curl` or `wget`, and `docker exec` wants a shell. As in Alpine, BusyBox is all but the first.
RUN apt-get -q update && apt-get -qy install --no-install-recommends busybox-static curl
RUN mkdir -p /tools/bin /tools/usr/bin /tools/usr/share && cp /bin/busybox /tools/bin && cp /usr/bin/curl /tools/usr/bin && cp -R /usr/share/doc /tools/usr/share
# The C library is in the image below.
RUN cp -L --parents $(ldd /usr/bin/curl | grep -o '/lib/[^ ]*' | grep -v '/lib\(c\|m\|resolv\)\.so') /tools/usr

FROM gcr.io/distroless/base-nossl-debian12@sha256:e35893f8ca1cabfbd60394af94899c20930c4615355adf97c5da660a51b61bca
ARG TARGETARCH
COPY --from=tools /tools /
COPY $TARGETARCH/program /usr/bin/
COPY $TARGETARCH/licences /usr/share/doc/sic
RUN ["/bin/busybox", "sh", "-c", "busybox --install -s && ln -s /usr/bin/sic /bin/meilisearch && ln -s /usr/bin/sic /meilisearch"]
# BusyBox's wget only tries the first address of `localhost`, which would be ::1, where nobody listens.
RUN ["sh", "-c", "echo 'precedence ::ffff:0:0/96 100' > /etc/gai.conf"]
WORKDIR /meili_data
ENV MEILI_HTTP_ADDR=0.0.0.0:7700
EXPOSE 7700
# No entry point: what follows the image's name is a whole command, such as `meilisearch --master-key KEY`.
CMD ["/bin/meilisearch"]
