# Takes the programs out of the archives that nightly.yml made. Nothing runs here, so one machine makes the image for both processors.
FROM gcr.io/distroless/base-nossl-debian12:nonroot@sha256:be40c00dfabd86576d92666e87e406714d5618342de1a0c213ad232de255172e
ARG TARGETARCH
COPY $TARGETARCH/program /usr/bin/
COPY $TARGETARCH/licences /usr/share/doc/sic
# The folder that Meilisearch's image uses. A new volume gets its owner from here.
COPY --chown=65532:65532 empty /meili_data
WORKDIR /meili_data
VOLUME /meili_data
ENV MEILI_HTTP_ADDR=0.0.0.0:7700
EXPOSE 7700
ENTRYPOINT ["/usr/bin/sic"]
