// SPDX-License-Identifier: GPL-2.0
/*
 * Test module for #141: switch USB2 LPM off in the tablet's dwc3 gadget at runtime.
 *
 * It does what the device-tree property snps,usb2-gadget-lpm-disable does, without
 * touching a partition: dwc3 reads the flag at every connect, and the gadget core
 * reads lpm_capable when it builds the BOS descriptor. Both take effect at the next
 * connection (mode none, then peripheral). Unloading puts the values back.
 */
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/usb/gadget.h>
#include "core.h"	/* drivers/usb/dwc3/core.h */

/* The layout of the running kernel (from its BTF, 6.12.69-android16-6-nitian2-4k). */
static_assert(sizeof(struct dwc3) == 1448);
static_assert(offsetof(struct dwc3, dev) == 368);
static_assert(offsetof(struct dwc3, gadget) == 848);
static_assert(offsetof(struct dwc3, lpm_nyet_threshold) == 1350);
static_assert(sizeof(struct usb_gadget) == 1056);
static_assert(offsetof(struct usb_gadget, name) == 96);
static_assert(sizeof(struct module) == 1600);
static_assert(offsetof(struct module, init) == 392);
static_assert(offsetof(struct module, exit) == 1528);

static struct device *dev;
static struct dwc3 *dwc;

static void set_lpm(bool on)
{
	unsigned long flags;

	spin_lock_irqsave(&dwc->lock, flags);
	dwc->usb2_gadget_lpm_disable = !on;
	dwc->gadget->lpm_capable = on;
	spin_unlock_irqrestore(&dwc->lock, flags);
	pr_notice("loa_usb_lpm_off: USB2 LPM %s from the next connection\n", on ? "on" : "off");
}

static int __init lpm_off_init(void)
{
	dev = bus_find_device(&platform_bus_type, NULL, "a600000.dwc3", device_match_name);
	if (!dev)
		return -ENODEV;
	dwc = dev_get_drvdata(dev);
	/* Refuse unless everything reads as the stock state. */
	if (!dwc || dwc->dev != dev || !dwc->gadget ||
	    strcmp(dwc->gadget->name, "dwc3-gadget") ||
	    dwc->lpm_nyet_threshold != 0xf || !dwc->has_lpm_erratum ||
	    dwc->usb2_gadget_lpm_disable || !dwc->gadget->lpm_capable) {
		pr_err("loa_usb_lpm_off: unexpected controller state, nothing changed\n");
		put_device(dev);
		return -EINVAL;
	}
	set_lpm(false);
	return 0;
}

static void __exit lpm_off_exit(void)
{
	set_lpm(true);
	put_device(dev);
}

module_init(lpm_off_init);
module_exit(lpm_off_exit);
MODULE_DESCRIPTION("Switch USB2 LPM off in the dwc3 gadget (test for issue 141)");
MODULE_LICENSE("GPL");
