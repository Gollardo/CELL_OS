// SPDX-License-Identifier: GPL-2.0-only
// The pinned Jupiter driver sets just the broadcast bit at probe time.
// Extend that filter through its serialized command API, without rebinding USB.
#include <linux/module.h>
#include <linux/etherdevice.h>
#include <linux/notifier.h>
#include "ps3_eurus.h"
#include "ps3_jupiter.h"

/* Filter slots measured on JUPITER-TWO-FW-20.0.12.p0. The upstream
 * CRC helper gives 57 and 184 for mDNS, neither worked on this device.
 * Keep the original broadcast entry on both load and unload.
 */
enum {
	CELL_BROADCAST = 253,
	CELL_MDNS_V4 = 84, /* 224.0.0.251 */
	CELL_MDNS_V6 = 6,  /* ff02::fb */
};

static int update_filter(enum ps3_eurus_cmd_id cmd,
			 struct ps3_eurus_cmd_mcast_addr_filter *filter)
{
	unsigned int status = 0;
	int ret;

	ret = ps3_jupiter_exec_eurus_cmd(cmd, filter, sizeof(*filter),
					 &status, NULL, NULL);
	if (ret)
		return ret;
	return status == PS3_EURUS_CMD_OK ? 0 : -EIO;
}

static int apply_filter(bool mdns)
{
	struct ps3_eurus_cmd_mcast_addr_filter filter = {};
	int ret;

	filter.word[CELL_BROADCAST / 32] = cpu_to_le32(1U << (CELL_BROADCAST % 32));
	if (mdns) {
		filter.word[CELL_MDNS_V4 / 32] |= cpu_to_le32(1U << (CELL_MDNS_V4 % 32));
		filter.word[CELL_MDNS_V6 / 32] |= cpu_to_le32(1U << (CELL_MDNS_V6 % 32));
	}
	/* SET adds bits. CLEAR uses a keep mask and never needs an empty mask. */
	ret = update_filter(PS3_EURUS_CMD_CLEAR_MCAST_ADDR_FILTER, &filter);
	if (ret)
		return ret;
	return update_filter(PS3_EURUS_CMD_SET_MCAST_ADDR_FILTER, &filter);
}

static int __init jupiter_mdns_init(void)
{
	return apply_filter(true);
}

static void __exit jupiter_mdns_exit(void)
{
	if (apply_filter(false))
		pr_warn("Jupiter: failed to restore broadcast-only filter\n");
}

module_init(jupiter_mdns_init);
module_exit(jupiter_mdns_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Add mDNS multicast groups to the CELL Jupiter broadcast filter");
