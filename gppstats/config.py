BSI_SOURCE_REGEX = (
    r"BSI \(DE\)|BSI\(DE\)|Federal Office for Information Security \(BSI\)|"
    r"BSI \(Germany\)|BSI"
)

SOURCE_PRESETS = {
    "bsi": BSI_SOURCE_REGEX,
    "huawei": r"Huawei|Hisilicon|HiSilicon",
}

SCAS_WI_REGEX = r"SCAS"

DELEGATES = [
    "Joerg Andreas",
    "Ben Lorenz",
    "Michael Doubrava",
    "Andreas Pashalidis",
    "Lisanne Gebhardt",
]

SCAS_CONTRIBUTORS = {
    "TELUS": r"TELUS|Telus",
    "Nokia": r"Nokia",
    "Hisilicon": r"Hisilicon|HiSilicon",
    "Qualcomm": r"Qualcomm|Qualcomm Incoporated|Qualcomm Incorporated",
    "Huawei": r"Huawei",
    "T-Mobile USA": r"T-Mobile USA Inc.T-Mobile US|T-Mobile USA Inc.|T-Mobile US|T-mobile|T-Mobile USA",
    "CAICT": r"CAICT",
    "IIT Bombay": r"IIT Bombay",
    "ZTE": r"ZTE|ZTE Corporation",
    "Deutsche Telekom": r"Deutsche Telekom AG|Deutsche Telekom|Deutsche Telecom",
    "Keysight Technologies": r"Keysight Technologies UK Ltd|Keysight Technologies|Keysight Technologies UK",
    "China Mobile": r"China Mobile|China Mobile \(Suzhou\) Software|China Mobile Com. Corporation",
    "BSI (DE)": r"BSI \(DE\)|BSI\(DE\)|BSI \(Germany\)|Federal Office for Information Security \(BSI\)|BSI",
    "Samsung": r"Samsung",
    "Telecom Italia Mobile": r"Telecom Italia Mobile",
    "MITRE": r"MITRE|MITRE Corporation",
    "China Telecom": r"China Telecom",
    "Ericsson": r"Ericsson|Ericson",
    "China Unicom": r"China Unicom",
    "ISSDU": r"ISSDU",
    "Nokia Shanghai Bell": r"Nokia Shanghai Bell",
}

COOP_GROUPING = {
    "Nokia": ["Nokia", "Nokia Shanghai Bell"],
    "Deutsche Telekom": ["Deutsche Telekom", "Deutsche Telekom AG", "DTAG", "Deutsche Telecom"],
    "MITRE": ["MITRE", "MITRE Corporation", "MITRE-FFRDC"],
    "Ericsson": ["Ericsson", "Ericson"],
    "Keysight": ["Keysight", "Keysight Technologies UK Ltd."],
    "T-Mobile": [
        "T-Mobile",
        "T-Mobile USA",
        "T-mobile",
        "T-Mobile USA Inc.T-Mobile US",
        "T-Mobile USA Inc.",
        "T-Mobile US",
        "TMO US",
    ],
    "Montsecure": ["Montsecure", "Radix Security", "Montsecure GmbH"],
    "Qualcomm": ["Qualcomm", "Qualcomm Incorporated"],
    "Rakuten Mobile": [
        "Rakuten Mobile",
        "Rakuten Mobile Inc.",
        "Rakuten Mobile, Inc",
        "Rakuten Mobile, Inc, Inc",
    ],
    "Philips": ["Philips", "Philips International B.V."],
    "Home Office": ["Home Offi", "Home Office", "UK Home Office"],
    "Huawei": ["Huawei", "HiSilicon", "Hisilicon", "Huawei; HiSilicon"],
    "ZTE": ["ZTE", "ZTE Corporation"],
    "Telecom Italia": ["Telecom Italia", "Telecom Italia Mobile"],
    "NTT Docomo": ["NTT Docomo", "NTT DOCOMO"],
    "UK Gov (NCSC,NPL,NTAC,..)": ["NCSC", "NPL", "NTAC", "DSIT"],
    "US Gov (NIST,NSA,FBI,...)": ["NSA", "US NSA", "FBI", "NIST"],
    "Comcast": ["Comcast Communications", "Comcast"],
}
