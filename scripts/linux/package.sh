#!/usr/bin/env bash
# Makes the Linux files: a portable archive, an AppImage, a DEB and an RPM. app.py runs it.
#   bash package.sh <version> <x64|arm64> <folder with the programs> <documents> <output folder>
set -euo pipefail
version=$1 arch=$2 programs=$(realpath "$3") documents=$(realpath "$4")
mkdir -p "$5"
output=$(realpath "$5")
here=$(cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=scripts/version.sh
source "$here/../version.sh"
icon=$APP_ROOT/assets/$APP_SLUG.svg
case "$arch" in
    x64) deb_arch=amd64 rpm_arch=x86_64 ;;
    arm64) deb_arch=arm64 rpm_arch=aarch64 ;;
    *) echo "Unknown architecture: $arch" >&2; exit 2 ;;
esac
for program in $APP_PROGRAMS; do right_version "$program" "$programs/$program"; done
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
# Files of the app for /usr/share, such as a menu entry of its own or a search provider.
share=$APP_ROOT/packaging/linux/share
entry=$stage/$APP_ID.desktop
if [[ -f "$share/applications/$APP_ID.desktop" ]]; then
    cp "$share/applications/$APP_ID.desktop" "$entry"
else
    cat > "$entry" <<ENTRY
[Desktop Entry]
Type=Application
Name=$APP_NAME
Comment=$APP_COMMENT
Exec=$APP_WINDOW
Icon=$APP_ID
Terminal=false
Categories=$APP_CATEGORIES
ENTRY
fi
desktop-file-validate "$entry"

link() { ln -s "$3" "$1/$2"; }
# shared <folder>: everything for /usr/share.
shared() {
    mkdir -p "$1"
    if [[ -d "$share" ]]; then cp -r "$share"/. "$1/"; fi
    install -Dm 644 "$entry" "$1/applications/$APP_ID.desktop"
    install -Dm 644 "$icon" "$1/icons/hicolor/scalable/apps/$APP_ID.svg"
}
kit=$stage/kit
mkdir "$kit"
for program in $APP_PROGRAMS; do install -m 755 "$programs/$program" "$kit/"; done
older_names link "$kit"
install -m 644 "$documents"/* "$kit/"
appimage=APP_APPIMAGE_$arch
bash "$here/appimage.sh" "$kit" "$entry" "$icon" "$APP_WINDOW" "$arch" "$version" "$output/${!appimage}"
# install.sh puts these in place.
if [[ -d "$share" ]]; then
    shared "$kit/share"
else
    install -m 644 "$entry" "$kit/"
    install -m 644 "$icon" "$kit/$APP_ID.svg"
fi
archive=APP_ARCHIVE_linux_$arch
# Names without ./ in front, so an install script can take out one program.
(cd "$kit" && tar --owner=0 --group=0 --sort=name -czf "$output/${!archive}" -- *)

tree=$stage/tree
for program in $APP_PROGRAMS; do install -Dm 755 "$programs/$program" "$tree/usr/bin/$program"; done
older_names link "$tree/usr/bin"
shared "$tree/usr/share"
install -d "$tree/usr/share/doc/$APP_SLUG"
install -m 644 "$documents"/* "$tree/usr/share/doc/$APP_SLUG/"

deb=$stage/deb
cp -a "$tree" "$deb"
ln -s LICENSE "$deb/usr/share/doc/$APP_SLUG/copyright"
mkdir "$deb/DEBIAN"
cat > "$deb/DEBIAN/control" <<CONTROL
Package: $APP_SLUG
Version: $version
Architecture: $deb_arch
Maintainer: $APP_MAINTAINER
Homepage: $APP_REPOSITORY
Section: $APP_SECTION
Priority: optional
Depends: libc6 (>= 2.35), ${APP_NEEDS}libegl1, libgl1, libwayland-client0, libx11-6, libx11-xcb1, libxcursor1, libxi6, libxkbcommon0, libxkbcommon-x11-0
Recommends: desktop-file-utils, shared-mime-info, xdg-utils$(
    if [[ -n "$APP_REPLACES" ]]; then printf "\n%s: ${APP_REPLACES// /, }" Conflicts Replaces Provides; fi)
Description: $APP_SUMMARY
$(sed 's/^/ /' <<< "$APP_DESCRIPTION")
CONTROL
dpkg-deb --root-owner-group --build "$deb" "$output/$APP_SLUG-linux-$arch.deb"

cat > "$stage/$APP_SLUG.spec" <<SPEC
%global debug_package %{nil}
%global _build_id_links none
%global __os_install_post %{nil}

Name: $APP_SLUG
Version: $version
Release: 1
Summary: $APP_SUMMARY
License: $APP_LICENSE
Vendor: $APP_PUBLISHER
URL: $APP_REPOSITORY
BuildArch: $rpm_arch
Requires: ${APP_NEEDS}xdg-utils
Requires: libEGL.so.1()(64bit), libGL.so.1()(64bit), libwayland-client.so.0()(64bit)
Requires: libX11.so.6()(64bit), libX11-xcb.so.1()(64bit), libXcursor.so.1()(64bit), libXi.so.6()(64bit)
Requires: libxkbcommon.so.0()(64bit), libxkbcommon-x11.so.0()(64bit)
Recommends: mesa-dri-drivers
$(for old in $APP_REPLACES; do printf '%s\n' "Provides: $old = %{version}-%{release}" "Obsoletes: $old < %{version}-%{release}"; done)

%description
$APP_DESCRIPTION

%install
mkdir -p "%{buildroot}"
cp -a "$tree/usr" "%{buildroot}/"

%files
$(cd "$tree" && find usr -not -type d -not -path "usr/share/doc/$APP_SLUG/*" -printf '"/%p"\n')
%{_datadir}/doc/$APP_SLUG
SPEC
rpmbuild --define "_topdir $stage/rpm" -bb "$stage/$APP_SLUG.spec"
cp "$stage"/rpm/RPMS/*/"$APP_SLUG"-*.rpm "$output/$APP_SLUG-linux-$arch.rpm"
