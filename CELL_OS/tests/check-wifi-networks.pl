use strict;
use warnings;
use File::Temp qw(tempdir);
use FindBin;
use Test::More;
require "$FindBin::Bin/../scripts/wifi/add-networks.pl";
umask 0077;
my $dir = tempdir(CLEANUP => 1);
my $path = "$dir/network.conf";
my $orig = "update_config=0\nnetwork={\n  ssid=aa\n}\n";
open my $out, '>', $path or die;
print $out $orig;
close $out;
sub content { open my $f, '<', $path or die; local $/; return scalar <$f> }
my $data = "bb " . ('0' x 64) . "\ncc " . ('1' x 64) . "\n";
my ($n, @removed);
my $fail = 1;
my $query = sub {
    my $c = shift;
    return "id=0\nwpa_state=COMPLETED" if $c eq 'STATUS';
    return '0' if $c =~ /^GET_NETWORK \d+ (?:priority|disabled)$/;
    return ++$n if $c eq 'ADD_NETWORK';
    if ($c =~ /^REMOVE_NETWORK (\d+)$/) { push @removed, $1; return 'OK' }
    return 'FAIL' if $fail && $c =~ /^ENABLE_NETWORK 2 /;
    return 'OK' if $c =~ /^ENABLE_NETWORK [1-9] no-connect$/ || $c =~ /^SET_NETWORK [1-9] /;
    die "Unexpected control command";
};
for my $bad ('bad', "aa " . ('2' x 64) . "\n" . "cc " . ('3' x 64) . "\n", $data) {
    eval { store_profiles($dir, $query, $bad) };
    ok($@, 'refuse malformed, duplicate or partially rejected inputs');
    is(content(), $orig, 'original retained');
}
is_deeply(\@removed, [1,2], 'only additions rolled back');
$fail = 0;
store_profiles($dir, $query, $data);
is(index(content(),$orig),0,'original unchanged');
is(scalar(() = content() =~ /priority=-1/g),2,'two fallback profiles');
is((stat $path)[2] & 0777, 0600, 'private');
eval { store_profiles($dir, $query, $data) };
like($@, qr/already configured/, 'no duplicates on retry');
done_testing;
