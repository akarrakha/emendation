#ifndef ZVM_H
#define ZVM_H

typedef unsigned char u8;
typedef unsigned int u32;
typedef int i32;

struct Config { u32 exposure, wifi_5g, wifi_b, wifi_c, mfnr, awb_lock, ftp; };
struct Node {
    const u32 *vtable;
    struct Node **children;
    i32 count;
    const void *properties;
    struct Node *parent;
    i32 depth, sort, order, serial, state;
};
_Static_assert(sizeof(struct Node) == 40, "Sony ARM menu node ABI");
_Static_assert(__builtin_offsetof(struct Node, children) == 4, "Sony children ABI");

#define PAGE_SIZE 4096u

/* CmnViewSettingNode objects and the shared base vtable (object vptr). */
#define BASE_VTABLE 0xfab968u
#define INIT_VA 0xb8e83cu
#define STOCK_CHILDREN 0xb8e7ddu
#define CHILDREN_SLOT 60

/* Existing six-row Exposure page (Tab 1 index 5, 6/11). */
#define EXPOSURE_NODE 0x10ea7d8u
#define ISO_RK_TABLE 0x10a280cu
#define ISO_RK_COUNT 34
#define ISO_VTABLE 0xfb2798u
/* Native Type24 ISO list (MFNR at index 0, ISO AUTO at index 1). */
#define ISO_TYPE24_TABLE 0x109224cu
#define ISO_TYPE24_COUNT 30
#define ISO_TYPE24_COUNT_VA 0x10a469cu
#define ISO_AUTO_NODE 0x10fec5cu
#define ISO_AUTO_VTABLE 0xfb2d38u
#define ISO_SRNUM_SLOT 0x24u
#define ISO_SRNUM_WRAPPER 0xb8e0d7u
#define ISO_SUBITEM_WRAPPER 0xb8e0cbu
#define ISO_SELECTED_WRAPPER 0xb8e0e3u
#define MFNR_NODE 0x10feab4u
#define MFNR_VTABLE 0xfacb80u
#define MFNR_DEFAULT_TABLE 0x109c3ecu
#define MFNR_DEFAULT_COUNT 40
#define MFNR_TYPE14_TABLE 0x10931bcu
#define MFNR_TYPE14_COUNT 22
#define MFNR_TYPE14_COUNT_VA 0x10949dcu
#define MFNR_AUTO_OPTION 0x10fc2ccu
#define MFNR_HIGH_51200_OPTION 0x10ef71cu
/* MFNR dual-column UI and High persistence patch sites (2.02 & 2.03). */
#define VIEW4_MFNR_MODE_VA 0x24f794u
#define VIEW2_MFNR_LEVEL_READ_VA 0x705ddcu
#define VIEW2_PROC_TO_MODEL_VA 0x59b184u
#define VIEW2_MODEL_TO_PROC_VA 0x59b210u
#define ISO_NODE 0x10e7d54u
#define METERING_NODE 0x10e818cu
#define FACE_NODE 0x10ea328u
#define CUSTOM_STEP_NODE 0x10ec0b0u

/* The four unlocked rows. */
#define MINSS_NODE 0x10e81b4u
#define MINSS_PROPERTIES 0x1110178u
#define MINSS_VTABLE BASE_VTABLE
#define SPOT_NODE 0x10e8e10u
#define SPOT_PROPERTIES 0x10f069cu
#define AEL_NODE 0x10eb110u
#define AEL_VTABLE 0xfb2c28u   /* _ZTV29CmnViewSettingNodeAelWShutter + 8 */
#define AEL_PROPERTIES 0x110b574u
#define STD_NODE 0x10ea8c8u
#define STD_PROPERTIES 0x11275a4u

/* Native AWB Lock (Shut. AWB Lock on Tab 1 Soft Skin page + AWB_LOCK_SUPPORT). */
#define SOFTSKIN_NODE 0x10eb8e0u
#define AWB_LOCK_NODE 0x10ea5d0u
#define AWB_LOCK_PROPERTIES 0x10ef754u
#define TAB1_PAGE_SOFTSKIN 0xdb0c0cu
#define TAB1_PAGE_SOFTSKIN_ROWS 0xc3128cu
#define VIEW2_AWB_LOCK_SUPPORT_VA 0x1c1804u

/* Native FTP unlock (2.02 & 2.03): dlopen redirect + ObjFtpClient lazy init +
   OEM A7C-order Network Tab 1/2 & 2/2 layout (insert FTP after SendToSmartphone,
   shift BluetoothSetting to Page 2/2 row 1). */
#define IM_DLOPEN_PLT_VA 0x00009108u
#define IM_DLOPEN_GOT_VA 0x000151dcu
#define LIBDL_DLOPEN_VA 0x00000bb0u
#define OBJ_FTP_LAZY_INIT_VA 0x0036817cu
#define TAB3_PAGE1_ROWS 0x00c2dbbcu
#define TAB3_PAGE2_ROWS 0x00c3092cu
#define NET_SMARTPHONE_CONN_NODE 0x010ebc50u
#define NET_SEND_SMARTPHONE_NODE 0x010e809cu
#define NET_BT_SETTING_NODE 0x010e877cu
#define NET_LOC_LINK_NODE 0x010e8a28u
#define NET_RESET_NODE 0x010e8434u
#define FTP_FUNC_NODE 0x010ec178u
#define FTP_FUNC_PROPERTIES 0x011fe860u
#define FTP_DMM_CTOR_VA 0x0001b44eu
#define FTP_DMM_DTOR_VA 0x0001b542u
#define FTP_DMM_CTOR_GOT 0x000276e8u
#define FTP_DMM_DTOR_GOT 0x00027b90u

/* Custom Key OEM 6-row layout helpers (CautionConfig.so 2.02 & 2.03). */
#define LEFT_BTN_VTABLE 0x01005010u
#define LEFT_EXP_NODE 0x011cc628u
#define LEFT_EXP1_NODE 0x011cc858u
#define LEFT_EXP2_NODE 0x011cb8e0u
#define LEFT_EXP1_VTABLE 0x01012dd8u
#define LEFT_EXP2_VTABLE 0x010138b0u
#define LEFT_EXP1_GETSUB 0x00d1daf8u
#define LEFT_EXP2_GETSUB 0x00d1dc40u

#define RIGHT_BTN_VTABLE 0x010044b0u
#define RIGHT_EXP_NODE 0x011c4068u
#define RIGHT_EXP1_NODE 0x011c6570u
#define RIGHT_EXP2_NODE 0x011c18e0u
#define RIGHT_EXP1_VTABLE 0x0100a660u
#define RIGHT_EXP2_VTABLE 0x0100a770u
#define RIGHT_EXP1_GETSUB 0x00d20550u
#define RIGHT_EXP2_GETSUB 0x00d20684u

#define DOWN_BTN_VTABLE 0x010120a8u
#define DOWN_EXP_NODE 0x011c7fd8u
#define DOWN_EXP1_NODE 0x011c2e98u
#define DOWN_EXP2_NODE 0x011c5a08u
#define DOWN_EXP1_VTABLE 0x0100ff68u
#define DOWN_EXP2_VTABLE 0x0100bd88u
#define DOWN_EXP1_GETSUB 0x00d19978u
#define DOWN_EXP2_GETSUB 0x00d19a84u

#define REC_EXP1_VTABLE 0x0101a300u
#define REC_WB1_VTABLE 0x0101e938u
#define STILL_DOWN_WB2_VTABLE 0x0100b5e0u
#define STILL_DOWN_WB2_PP_NODE 0x011c8140u
#define STILL_DOWN_WB2_SS_NODE 0x011cce20u
#define MOVIE_DOWN_WB2_VTABLE 0x00fdee40u
#define MOVIE_DOWN_WB2_PP_NODE 0x011800dcu
#define MOVIE_DOWN_WB2_SS_NODE 0x0117a4d4u
#define STILL_C1_NET_VTABLE 0x01024678u
#define STILL_TRASH_NET_VTABLE 0x01008238u
#define STILL_CENTER_NET_VTABLE 0x00fffcc0u
#define STILL_LENS_NET_VTABLE 0x010282b0u
#define MOVIE_CENTER_NET_VTABLE 0x00fd9630u

/* Tab 1 page table in viewUnified2.so.  The 12th static slot belongs to the
   adjacent SetupUSBConnection array and must never be written. */
#define TAB1_PAGES 0xc2ad78u
#define TAB1_PAGE_EXPOSURE 0xdb1df8u
#define TAB1_PAGE_FLASH 0xdb036cu
#define TAB1_PAGE_COUNT 11

#define WIFI_VA 0xd778e4u
#define BACKUP_READ_VA 0x1204u
#define CAUTION_BKUP_READ_GOT 0x1035a54u
#define MODEL_ID_PROP 0x01070316u
#define WLAN_B 0x00a5000bu
#define WLAN_C 0x00a5000cu
#define WIFI_MENU 0x01071c54u

long zvm_sys(long n, long a, long b, long c, long d, long e, long f);
long zvm_clone(void *stack);
void zvm_worker(void);
void zvm_init(void);
#endif
