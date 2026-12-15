#!/usr/bin/perl
# Extend the existing, root-only CELL profile without reassociating the live link.
use strict;
use warnings;
use Socket qw(AF_UNIX SOCK_DGRAM sockaddr_un);
use File::Temp qw(tempfile tempdir);
use IO::Handle;

sub request {
    my ($sock, $cmd) = @_;
    local $SIG{ALRM} = sub { die "Control timeout\n" };
    alarm 4;
    defined(send($sock, $cmd, 0)) or die "Control send failed\n";
    defined(recv($sock, my $reply, 8192, 0)) or die "Control read failed\n";
    alarm 0;
    chomp $reply;
    return $reply;
}

sub store_profiles {
    my ($dir, $query, $input) = @_;
    my $path = "$dir/network.conf";
    my @stat = lstat $path;
    die "Unsafe configuration\n" unless -f _ && $stat[4] == $> && ($stat[2] & 0777) == 0600;
    open my $fh, '<', $path or die "Cannot open configuration\n";
    my $config = do { local $/; <$fh> };
    close $fh;
    die "Unexpected configuration\n" unless $config =~ /^update_config=0$/m && $config =~ /\}\n\z/;
    my @saved = $config =~ /^\s*ssid=([0-9a-f]+)$/mg;
    my @items = split /\n/, $input;
    die "Expected two profiles\n" unless @items == 2;
    my @profiles;
    my %seen = map { $_ => 1 } @saved;
    for my $line (@items) {
        my ($name, $key) = $line =~ /\A((?:[0-9a-f]{2}){1,32}) ([0-9a-f]{64})\z/;
        die "Bad profile\n" unless defined $key;
        die "Name already configured\n" if $seen{$name}++;
        my @fields = ("ssid=$name", 'scan_ssid=0', 'proto=RSN', 'key_mgmt=WPA-PSK',
                      'pairwise=CCMP', 'priority=-1', "psk=$key");
        push @profiles, \@fields;
        $config .= "network={\n" . join('', map { "  $_\n" } @fields) . "}\n";
    }

    my $status = $query->('STATUS');
    my ($active) = $status =~ /^id=(\d+)$/m;
    die "No active connection\n" unless defined $active && $status =~ /^wpa_state=COMPLETED$/m;
    die "Primary profile required\n" unless @saved && $query->("GET_NETWORK $active priority") eq '0';
    my @ids;
    my ($tmp, $name) = tempfile('.profiles-XXXXXXXX', DIR => $dir, UNLINK => 1);
    print $tmp $config or die "Write failed\n";
    $tmp->flush && $tmp->sync && close($tmp) or die "Sync failed\n";
    eval {
        for my $fields (@profiles) {
            my $id = $query->('ADD_NETWORK');
            die "Cannot add network\n" unless $id =~ /\A\d+\z/ && $id != $active;
            push @ids, $id;
            for my $field (@$fields) {
                my ($key, $value) = split /=/, $field, 2;
                die "Rejected field $key\n" unless $query->("SET_NETWORK $id $key $value") eq 'OK';
            }
        }
        for my $id (@ids) {
            die "Cannot enable backup\n" unless $query->("ENABLE_NETWORK $id no-connect") eq 'OK';
            die "Backup disabled\n" unless $query->("GET_NETWORK $id disabled") eq '0';
        }
        my $now = $query->('STATUS');
        die "Link changed\n" unless $now =~ /^id=$active$/m && $now =~ /^wpa_state=COMPLETED$/m;
        rename $name, $path or die "Cannot publish profiles\n";
        1;
    } or do {
        my $error = $@;
        for my $id (@ids) { eval { $query->("REMOVE_NETWORK $id") } }
        die $error;
    };
}

unless (caller) {
    die "Root required\n" if $>;
    umask 0077;
    my $dir = '/etc/cell-wifi';
    my @stat = lstat $dir;
    die "Unsafe directory\n" unless -d _ && !$stat[4] && ($stat[2] & 0777) == 0700;
    open my $handle, '<', $dir or die "Cannot access directory\n";
    flock($handle, 2) or die "Cannot lock directory\n";
    my $tmp = tempdir('cell-wifi-XXXXXXXX', DIR => '/run', CLEANUP => 1);
    socket(my $sock, AF_UNIX, SOCK_DGRAM, 0) or die "Cannot create socket\n";
    bind($sock, sockaddr_un("$tmp/ctrl")) or die "Cannot bind socket\n";
    connect($sock, sockaddr_un('/run/wpa_supplicant/enu2i4')) or die "Supplicant unavailable\n";
    my $data = do { local $/; <STDIN> };
    store_profiles($dir, sub { request($sock, @_) }, $data);
    $handle->sync or die "Directory sync failed\n";
    print "OK\n";
}
1;
