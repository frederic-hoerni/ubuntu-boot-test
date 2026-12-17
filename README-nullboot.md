# Testing nullboot

This page explains how to use ubuntu-boot-test for testing nullboot packages.

Prerequisites for running the nullboot tests:
- ukify (package systemd-ukify)
- qemu-nbd (package qemu-utils)
- chroot
- host and tested image have the same CPU architecture (amd64,...)

Tested images: jammy, resolute, noble


## How it works

The ubuntu-boot-test nullboot script (`ubuntu_boot_test/cmd_nullboot.py`) does
the following:
- download a public base cloud image from `http://cloud-images.ubuntu.com`
  (eg: [noble/latest for amd64](http://cloud-images.ubuntu.com/azure/autopkgtest/tpm-fde/noble/latest/noble-server-cloudimg-amd64-azure.fde.vhd.tar.gz))
- encrypt and deploy it to a confidential cloud image
- start a VM with this confidential cloud image
- run a set of tests against it


## Basic test campaign

A basic test campaign on a specific nullboot deb package looks like (as root):
```
for release in jammy resolute noble; do
    ./ubuntu_boot_test_run nullboot \
        -r $release -a amd64 \
        nullboot_<version>_<arch>.deb
done
```


## autopkgtest

Nullboot tests are not part of autopkgtest of ubuntu-boot-test.


## Transitioning deployment from encrypt-cloud-image to nullboot

As of today (December 2026), deployment of confidential Ubuntu cloud images
must be done with encrypt-cloud-image. This is the path taken by the default
`ubuntu_boot_test_run` script, as mentioned above.

In the future, base Ubuntu cloud images will ship with a version of nullboot
that replaces encrypt-cloud-image. To test this configuration without waiting
for these cloud image to be ready, you may use the following command line
options:

- `--deploy-mechanism nullboot`: use the nullboot program inside the base cloud
  image to deploy the confidential cloud image. This requires the host to have
  the same CPU arch as the base cloud image, and a compatible ABI.

- `--preinstall`: This pre-installs the nullboot package in the base image, and
  is needed for the deploy mechanism 'nullboot' as long as the base cloud
  images don't have a nullboot version that can replace encrypt-cloud-image.

Example:
```
./ubuntu_boot_test_run nullboot -r noble -a amd64 \
    --deploy-mechanism nullboot \
    --preinstall \
    nullboot_0.6.1-0ubuntu3_amd64.deb
```
