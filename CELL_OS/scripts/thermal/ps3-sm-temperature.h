/* SPDX-License-Identifier: GPL-2.0-only */
/* Byte layout for the PS3 System Manager temperature service.
 * Types u8/u16/u32 and errno values are provided by the caller.
 * Only two fixed sensor requests. No generic command transport.
 */
#ifndef CELL_PS3_SM_TEMPERATURE_H
#define CELL_PS3_SM_TEMPERATURE_H

#define CELL_SM_TEMP_SID 13
#define CELL_SM_TEMP_REPLY_SID 14
#define CELL_SM_TEMP_REQUEST_BYTES 20
#define CELL_SM_TEMP_DATA_BYTES 8

static inline int cell_sm_temp_request(u8 *packet, unsigned int zone, u32 tag)
{
	unsigned int i;

	if (zone > 1 || !tag)
		return -EINVAL;
	for (i = 0; i < CELL_SM_TEMP_REQUEST_BYTES; i++)
		packet[i] = 0;
	packet[0] = 1;
	packet[1] = 16;
	packet[7] = 4;
	packet[9] = CELL_SM_TEMP_SID;
	packet[12] = tag >> 24;
	packet[13] = tag >> 16;
	packet[14] = tag >> 8;
	packet[15] = tag;
	packet[16] = 1;
	packet[17] = zone;
	return 0;
}

/* SID and tag echo are hypotheses until checked against this firmware.
 * Never attribute an uncorrelated answer to the current sensor.
 */
static inline int cell_sm_temp_decode(unsigned int zone, u32 expected_tag,
				      u16 sid, u32 received_tag, const u8 *p,
				      unsigned int length, long *millidegrees)
{
	if (zone > 1 || !expected_tag || received_tag != expected_tag)
		return -EPROTO;
	if (sid != CELL_SM_TEMP_SID && sid != CELL_SM_TEMP_REPLY_SID)
		return -EPROTO;
	if (length != CELL_SM_TEMP_DATA_BYTES || p[0] != 1 || p[1] != zone)
		return -EPROTO;
	if (p[2])
		return -EIO;
	/* Reject missing/sentinel values, not a thermal policy threshold. */
	if (!p[4] || p[4] >= 128)
		return -ERANGE;
	*millidegrees = p[4] * 1000L + ((p[5] * 1000L + 128) >> 8);
	return 0;
}
#endif
