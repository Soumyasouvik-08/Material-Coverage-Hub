# mongo:7 already ships mongodump / mongorestore (same major version as the server) and bash.
FROM mongo:7
COPY backup.sh /usr/local/bin/backup.sh
RUN chmod +x /usr/local/bin/backup.sh
HEALTHCHECK --interval=1h --timeout=10s --start-period=26h --retries=1 \
  CMD find /backups/.last_ok -mmin -1560 | grep -q . || exit 1
ENTRYPOINT ["/usr/local/bin/backup.sh"]
CMD ["daemon"]
