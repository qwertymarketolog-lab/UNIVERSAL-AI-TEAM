# Computer and Infrastructure Management

## Scope
Central inventory and controlled maintenance of development machines, servers, containers, services, networks, storage and backups.

## Inventory fields
- machine ID / hostname (avoid publishing public IPs unless needed);
- OS and version, architecture, hardware summary;
- roles: development, test, staging, production;
- project checkouts and their verified Git remotes;
- services, ports, containers and dependencies;
- backup locations, last successful backup and restore test;
- access method and responsible owner (never credentials);
- last checked timestamp and evidence source.

## Safe operating sequence
1. Read-only discovery.
2. Classify environment and business impact.
3. Identify affected services and dependencies.
4. Propose exact change and rollback.
5. Obtain approval.
6. Back up or snapshot when appropriate.
7. Apply the smallest change.
8. Verify health and report evidence.

Do not store passwords, SSH private keys, tokens, recovery codes or full secret-bearing configuration files in this repository.
