// SPDX-License-Identifier: GPL-2.0-only
// One-shot compatibility check on an idle CELL station. No association.
#include <linux/module.h>
#include <linux/delay.h>
#include <linux/ieee80211.h>
#include <linux/netdevice.h>
#include <linux/rtnetlink.h>
#include <linux/notifier.h>
#include "ps3_eurus.h"
#include "ps3_jupiter.h"

static bool probe;
module_param(probe, bool, 0);
static bool binary;
module_param(binary, bool, 0);
static bool sae_first;
module_param(sae_first, bool, 0);

/* A successful SET only proves the selector was accepted by the parser.
 * The ordinary STA driver sends a fresh config before every association.
 * Never request a key or send a network name, an address or ASSOCIATE.
 */
static int set_suite(struct ps3_eurus_cmd_wpa_config *cfg, u32 akm,
		     unsigned int *status)
{
	cfg->akm_suite = cpu_to_be32(akm);
	*status = 0;
	return ps3_jupiter_exec_eurus_cmd(PS3_EURUS_CMD_SET_WPA_CONFIG,
					 cfg, sizeof(*cfg), status, NULL, NULL);
}

static int compare_suites(void)
{
	struct ps3_eurus_cmd_wpa_config cfg = {
		.unknown = 1,
		.security_mode = PS3_EURUS_WPA_SECURITY_WPA2,
		.psk_type = binary ? PS3_EURUS_WPA_PSK_BIN : PS3_EURUS_WPA_PSK_PASSPHRASE,
		.group_cipher_suite = cpu_to_be32(WLAN_CIPHER_SUITE_CCMP),
		.pairwise_cipher_suite = cpu_to_be32(WLAN_CIPHER_SUITE_CCMP),
	};
	unsigned int control = 0, repeat = 0, sae = 0, after = 0;
	int ret;

	/* Non-secret synthetic input. Same bytes for both AKMs. */
	memset(cfg.psk, 'T', 32);
	/* A second text SET can time out even with PSK. In isolated trials
	 * send exactly one request per load, separated by userspace. */
	if (sae_first) {
		ret = set_suite(&cfg, WLAN_AKM_SUITE_SAE, &sae);
		goto out;
	}
	ret = set_suite(&cfg, WLAN_AKM_SUITE_PSK, &control);
	if (!binary || ret || control != PS3_EURUS_CMD_OK)
		goto out;
	/* Control for repeating SET before association, with equal pauses. */
	msleep(250);
	ret = set_suite(&cfg, WLAN_AKM_SUITE_PSK, &repeat);
	if (ret || repeat != PS3_EURUS_CMD_OK)
		goto out;
	msleep(250);
	ret = set_suite(&cfg, WLAN_AKM_SUITE_SAE, &sae);
	if (ret)
		goto out; /* Never issue further commands after a transport failure. */
	msleep(250);
	ret = set_suite(&cfg, WLAN_AKM_SUITE_PSK, &after);
	if (!ret && after != PS3_EURUS_CMD_OK)
		ret = -EIO;
out:
	pr_info("CELL Jupiter AKM %s: PSK=%u repeat=%u SAE=%u PSK-after=%u error=%d\n",
		binary ? "binary" : "text", control, repeat, sae, after, ret);
	return ret;
}

static int __init cell_sae_init(void)
{
	struct net_device *dev;
	int ret = -EBUSY;

	BUILD_BUG_ON(sizeof(struct ps3_eurus_cmd_wpa_config) != 79);
	if (!probe || (sae_first && binary))
		return -EINVAL;
	/* Keep the station down for the entire comparison. */
	rtnl_lock();
	dev = __dev_get_by_name(&init_net, "enu2i4");
	if (!dev || !dev->dev.parent || !netif_device_present(dev) ||
	    strcmp(dev_driver_string(dev->dev.parent), "ps3_jupiter_sta") ||
	    netif_running(dev) || netif_carrier_ok(dev))
		goto out;
	ret = compare_suites();
out:
	rtnl_unlock();
	return ret;
}

static void __exit cell_sae_exit(void) {}
module_init(cell_sae_init);
module_exit(cell_sae_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Offline PS3 Jupiter station AKM selector comparison");
