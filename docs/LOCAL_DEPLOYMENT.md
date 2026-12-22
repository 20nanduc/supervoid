# Local deployment

For this cumulative 0.1.9 candidate use [Integrated owner acceptance](INTEGRATED_ACCEPTANCE.md), not historical R5 build instructions. The platform source implements a separate Docker project atlas-engine-integrated-local, database volume atlas-engine-integrated-local_data, and per-user private state ATLAS-ENGINE-INTEGRATED-V1. The intended portal is loopback port 8766; PostgreSQL has no published host port.

The canonical builder regenerates the frontend production assets and backend/container context outside source, and requires 116 backend and 52 frontend logic tests, TypeScript and Vite builds. It creates a build receipt; it does not start the platform. An initialized platform is bound to its cluster and image identity.

Historical R5 PostgreSQL/browser acceptance is not acceptance of this candidate. The current fourth migration, real PostgreSQL adapter, Windows deployment, production React build and browser tests remain open. The SQLite synthetic transfer lab is not a deployed database substitute. There is no upgrade/migration of R5 data, remote hosting, public registry or actual agent execution. Use stop (not down -v); preserve both old and new volumes.
