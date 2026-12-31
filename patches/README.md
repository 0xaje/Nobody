# Patches

Changes to other projects, kept apart from Nobody's own code and under those projects' licences.

## virtax/0001-accept-disks-that-hold-the-same.patch

For virtax 0.1.29 (commit 9b72aa8), in its core, so under virtax's core licence. It lets a machine start from a point over a
disk written anew, when the disk has the label `virtax.same-as` with the id of the point's disk. Why: decision 12 in
`DECISIONS.md`. The rule is part of the state that every node applies, so all of a cluster's control, worker and ingress
programs must be built with it.

    git clone --depth 1 -b v0.1.29 https://github.com/boxd-sh/virtax && cd virtax
    ./setup --release
    git apply .../patches/virtax/0001-accept-disks-that-hold-the-same.patch
    cargo test --locked --package virtax-cluster --lib
    cargo build --release --locked --package virtax-control --package virtax-worker --package virtax-ingress

Then put the three programs in place of those in `/usr/local/bin` and restart `virtax-control`, `virtax-ingress`,
`virtax-storage` and `virtax-worker`. On 4 processors and 16 GiB the build took 14 minutes. Its last step links three large programs at once and
needs about 12 GiB.
