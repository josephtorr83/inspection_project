from pathlib import Path
from pypdf import PdfReader
from dataclasses import dataclass, asdict
import csv
import re
import os
import glob

######---Block for getting the last 4 digits of the VIN---######
def getVinLast4(text):
    vinMatch = re.search(r'[A-HJ-NPR-Z0-9]{17}', text)
    if vinMatch:
        vin = vinMatch.group(0)
        last4 = (vin[-4:])
    else:
        print("VIN not found")
    return last4

######---Block to get the date of inspection---######
def getDate(text):
    dateMatch = re.search(r'\d{2}/\d{2}/\d{4}', text) #search for date
    if dateMatch:
        date = dateMatch.group(0)
    return date

######---Block to get the sticker numbers---######
def getStickerNum(text):
    isRejected = "REJECTED" in text
    if isRejected:
        insertNum = "REJ"
        longNums = re.findall(r'\b(\d{8,9})\b', text)
        stickerCandidates = [n for n in longNums if not n.startswith("152")]
        stickerNum = stickerCandidates[0] if stickerCandidates else "N/A"
    else:
        passMatch = re.search(r'\b([A-Z]\d{7})\b', text)                            # 1. Get the Sticker Number
        stickerNum = passMatch.group(1) if passMatch else "N/A"
        inspectorMatch = re.search(r'\d{5}\s*-\s*[A-Z, ]+', text)                      # 2. Get the Month Insert by anchoring to the Inspector
                                                                                       # Look for the Inspector ID pattern (5 digits - NAME)
        if inspectorMatch:
            afterInspector = text[inspectorMatch.end():]                            # Grab all the text that comes AFTER the inspector's name
            insertMatch = re.search(r'\b(\d{6,8})\b', afterInspector)                 # The Month Insert is the very first 6 to 8 digit number we see
            if insertMatch:
                insertNum = insertMatch.group(1)
            else:
                insertNum = stickerNum[1:] if stickerNum != "N/A" else "N/A"
        else:
            insertNum = stickerNum[1:] if stickerNum != "N/A" else "N/A"
    return stickerNum, insertNum

######---Block for getting inspector's name and the year the vehicle was built---###
def getName_YearBuilt(text):
    inspectorMatch = re.search(r'\d{5}\s*-\s*([A-Z, ]+)', text)
    if inspectorMatch:
        inspName = inspectorMatch.group(1).split('\n')[0].strip()
    else:
        inspName = "N/A"
    dateMatch = re.search(r'\d{2}/\d{2}/(\d{4})', text)
    inspYear = dateMatch.group(1) if dateMatch else "2026"  
    allYears = re.findall(r'\b(19[89]\d|20[0-2]\d)\b', text)
    carYears = [y for y in allYears if y != inspYear]
    if carYears:
        yearBuilt = carYears[0]
    else:
        yearBuilt = inspYear  
    return yearBuilt, inspName

######---Block for getting the Vehicle Make, Body type, and odometer---######
def getMakeBodyOdo(text):
    ###Get Make###
    makeMatch = re.search(
    r'\b(CHEVROLET|JAGUAR|FORD|TOYOTA|HONDA|NISSAN|DODGE|JEEP|RAM|GMC|HYUNDAI|KIA|SUBARU|BMW|MERCEDES|VOLKSWAGEN|MAZDA|LEXUS|ACURA|AUDI|VOLVO|BUICK|CADILLAC|CHRYSLER|LINCOLN|MITSUBISHI|PORSCHE|TESLA|LAND ROVER|INFINITI)\b',
    text,
    re.IGNORECASE
    )
    make = makeMatch.group(1).upper() if makeMatch else "N/A"
    ###Get Body Type###
    bodyMatch = re.search(
    r'\b(CAR\s+[1-4]\s+DOOR|TRUCK|SUV|VAN|MOTORCYCLE|TRAILER|BUS|MOTOR\s*HOME)\b',
    text,
    re.IGNORECASE
    )
    bodyType = bodyMatch.group(1).upper() if bodyMatch else "N/A"
    ###Get Odometer###
    dateMatch = re.search(r'\d{2}/\d{2}/(\d{4})', text)
    inspYear = dateMatch.group(1) if dateMatch else "2026"
    vinMatch = re.search(r'[A-HJ-NPR-Z0-9]{17}', text)
    afterVin = text.split(vinMatch.group(0))[-1] if vinMatch else text
    rawCandidates = re.findall(r'\b(\d{3,6})\b(?!\.\d)', afterVin)
    odoCandidates = [n for n in rawCandidates if n != inspYear]
    odometer = odoCandidates[0] if odoCandidates else "N/A"
    return make, bodyType, odometer

######---Block for getting the license plate---######
def getLicensePlate(text: str) -> str:
    stdMatch = re.search(r'\b([A-Z]{3}-?\d{4})\b', text)                    # 1. Fast-Track: Standard VA plates (3 letters + 4 numbers, e.g., UPT1001)
    if stdMatch:
        return stdMatch.group(1).replace('-', '')
    labelMatch = re.search(r'License(?: No\.?| Plate)?\s*:?\s*([A-Z0-9]{2,7})\b', text, re.IGNORECASE)           # 2. Look right next to the "License" label
    if labelMatch:
        plateCandidate = labelMatch.group(1).upper()
        # If the field was blank, pypdf often grabs the next column header (like MAKE)
        if plateCandidate not in ("MAKE", "BODY", "TYPE", "YEAR", "VIN"):
            return plateCandidate
    candidates = re.findall(r'\b[A-Z0-9]{3,7}\b', text)                            # 3. Fallback: Mixed Alphanumeric (must have BOTH letters and numbers)
                                                                                 # This catches custom plates like "VA123" but completely ignores "INSTALL", "STATE", "LF"
    for token in candidates:
        tokenUpper = token.upper()
        if any(c.isalpha() for c in tokenUpper) and any(c.isdigit() for c in tokenUpper):                # Must contain at least one letter AND at least one number
            if not tokenUpper.startswith("1G1"):                                              # Skip the VIN prefix if it got separated
                return tokenUpper
    return "N/A"

sourceDir = r"C:\Users\josep\Projects\Python_practice\inspection_project\inspections"                                # 1. Define your source directory and the output CSV path
csvFilename = os.path.join(sourceDir, "inspection_log.csv")
fileExists = os.path.isfile(csvFilename)  
existingStickers = set()
if fileExists:
    with open(csvFilename, mode='r', encoding='utf-8') as readFile:
        reader = csv.reader(readFile)
        next(reader, None)
        for row in reader:
            if row:
                existingStickers.add(row[0])                            # 2. Check if the CSV already exists
with open(csvFilename, mode='a', newline='', encoding='utf-8') as csvFile:           # 3. Open the CSV file once for appending
    writer = csv.writer(csvFile)
    if not fileExists:                                                     # Write the header if it's a brand new file
        writer.writerow([
            "Sticker Number", "Month Insert", "Date", "Inspector", 
            "Odometer", "Make", "Body Type", "Year", "License Plate", "Last 4 VIN"
        ])
    pdfFiles = glob.glob(os.path.join(sourceDir, "inspection*.pdf"))             # 4. Find all PDF files in the sourceDir         The r"*.pdf" tells it to only grab PDFs, ignoring python files or CSVs
    print(f"Found {len(pdfFiles)} PDFs to process in {sourceDir}\n")
    for pdfPath in pdfFiles:                                                         # 5. Loop through each PDF file one by one
        filename = os.path.basename(pdfPath)                                 # Get just the file name (e.g., "inspection-2026.pdf") for logging
        print(f"Processing: {filename}...")
        reader = PdfReader(pdfPath)                                        # Open and extract text from the current PDF in the loop
        text = reader.pages[0].extract_text()
        plate = getLicensePlate(text)
        make, bodyType, odometer = getMakeBodyOdo(text)
        yearBuilt, inspName = getName_YearBuilt(text)
        stickerNum, insertNum = getStickerNum(text)
        last4 = getVinLast4(text)
        last4Formatted = f"'{last4}"
        date = getDate(text)
        if stickerNum not in existingStickers:
            writer.writerow([                                               # 6. Write the extracted data for this specific PDF as a new row # (Make sure these variables match what your functions returned)
                stickerNum, insertNum, date, inspName, 
                odometer, make, bodyType, yearBuilt, plate, last4Formatted                                                                                                                      #05-12-2018                                                                                                 #joseph torruella
            ])
            existingStickers.add(stickerNum)
            print(f"Added {stickerNum} to CSV.")
        else:
            print(f"Skipped {stickerNum} - already exists in CSV.")

os.startfile(csvFilename)
print("\nAll files processed and saved to OpenOffice Calc successfully!")
#joseph torruella