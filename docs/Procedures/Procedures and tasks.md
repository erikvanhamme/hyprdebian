A procedure is a list of steps that reaches one goal, such as a new offline vault. Each step is a short line that says what to do, with a link to the task or the procedure that does it: a procedure can be a step of another, such as [New offline vault](New%20offline%20vault.md) in [New Estate](New%20Estate.md), and the tasks are the leaves of that tree. A procedure holds no commands of its own.

A task is a small piece of work that more than one procedure can use, in the order each needs, such as [Set up a vault stick](Tasks/Set%20up%20a%20vault%20stick.md) or [Start a vault session](Tasks/Start%20a%20vault%20session.md). The tasks are in the folder `Tasks`. A task:
- does one thing, and fits on at most 2 pages when printed, as a vault session runs offline from the printed tasks;
- starts with what it does, in a sentence or two;
- has the parts **Needs**, what must be there or done before, with links to the tasks that do it; **Steps**, numbered, with every command to type; and **Done when**, how to tell it worked;
- names the devices and mount points as the other tasks do, see [Start a vault session](Tasks/Start%20a%20vault%20session.md#device-names);
- links to the page of the package or the topic for the why, and to the man page for the options, rather than explaining them.

## Procedures
- [New Estate](New%20Estate.md)
  - [Build for a new estate](Build%20for%20a%20new%20estate.md)
  - [New offline vault](New%20offline%20vault.md)
  - [New VM host](New%20VM%20host.md)
  - [New first manager](New%20first%20manager.md)
  - [New ca](New%20ca.md)
  - [New repo](New%20repo.md)
  - [New dash](New%20dash.md)
  - [First manager joins the estate](First%20manager%20joins%20the%20estate.md)
  - [Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md), for `vmhost`
- [Installing and enrolling a new system](Installing%20and%20enrolling%20a%20new%20system.md)
- [Encrypt a data pool](Encrypt%20a%20data%20pool.md)

## Data pools
Every data pool is encrypted at its root, with a pool key on the rpool ([ADR 0015](../adr/0015-data-pools-encrypted-at-the-root.md)). The tasks of the data pools:
- [Make a pool key](Tasks/Make%20a%20pool%20key.md)
- [Print the pool key](Tasks/Print%20the%20pool%20key.md)
- [Back up the pool keys](Tasks/Back%20up%20the%20pool%20keys.md)
- [Create a data pool](Tasks/Create%20a%20data%20pool.md)
- [Recreate a pool encrypted](Tasks/Recreate%20a%20pool%20encrypted.md)

A new data pool takes the first four, in that order. A data pool that is not encrypted yet takes the procedure [Encrypt a data pool](Encrypt%20a%20data%20pool.md), which ends with the last.
