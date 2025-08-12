import os
import struct
import subprocess
import re

BIOS_FILENAME = "bios.bin"
VBT_SIGNATURE = b"$VBT"
VBT_SIZE_OFFSET = 0x18


def ensure_bios_file():
    """
    Check if bios.bin exists, if not attempt to create it using flashrom.
    Returns True if file is ready, False on failure.
    """
    print(f"--- Step 1: Checking for BIOS firmware file '{BIOS_FILENAME}' ---")
    if os.path.exists(BIOS_FILENAME):
        print(f"File '{BIOS_FILENAME}' exists.")
        return True

    print(f"File '{BIOS_FILENAME}' not found, attempting to create with flashrom...")

    # Build command using -p internal for onboard SPI flash
    command = ["sudo", "flashrom", "-p", "internal", "-r", BIOS_FILENAME]

    try:
        # Run command securely with better control
        process = subprocess.run(command, check=True, capture_output=True, text=True)
        print("flashrom command executed successfully")
        print(f"STDOUT:\n{process.stdout}")
        if process.stderr:
            print(f"STDERR:\n{process.stderr}")

        if os.path.exists(BIOS_FILENAME):
            print(f"Successfully created '{BIOS_FILENAME}'.")
            return True
        else:
            print(
                f"Error: flashrom reported success but output file '{BIOS_FILENAME}' not found."
            )
            return False

    except FileNotFoundError:
        print(
            "Error: 'sudo' or 'flashrom' command not found. Ensure flashrom is installed and permissions configured."
        )
        return False
    except subprocess.CalledProcessError as e:
        print(f"Error: flashrom command failed with return code: {e.returncode}")
        print(f"STDOUT:\n{e.stdout}")
        print(f"STDERR:\n{e.stderr}")
        print("Please check flashrom permissions and hardware compatibility.")
        return False


def get_vbt_size_from_tool():
    """
    Use intel_vbt_decode tool to parse bios.bin and return official VBT size.
    Returns VBT size (int) or None on failure.
    """
    print("\n--- Step 2: Getting expected VBT size using intel_vbt_decode tool ---")
    command = ["intel_vbt_decode", BIOS_FILENAME]
    try:
        process = subprocess.run(command, check=True, capture_output=True, text=True)

        # Parse VBT size from output using regex
        # Matches "VBT size: 0x... (ddddd)" and extracts decimal number
        match = re.search(r"VBT size:.*?\((.*?)\)", process.stdout)

        if match:
            vbt_size = int(match.group(1))
            print(f"Tool reported VBT size: {vbt_size} bytes.")
            return vbt_size
        else:
            print("Warning: Failed to parse VBT size from intel_vbt_decode output.")
            return None

    except FileNotFoundError:
        print(
            "Warning: 'intel_vbt_decode' command not found. Cross-validation unavailable."
        )
        print("   (On Debian/Ubuntu, try 'sudo apt install intel-gpu-tools')")
        return None
    except subprocess.CalledProcessError as e:
        print(
            "Warning: intel_vbt_decode execution failed. Cross-validation unavailable."
        )
        print(f"    Error: {e.stderr.strip()}")
        return None


def extract_and_verify_vbios_rom():
    """
    Main function: Read BIOS, find all VBT instances, extract them,
    and verify against tool-reported size.
    """
    # Step 1: Ensure BIOS file exists
    if not ensure_bios_file():
        return

    # Step 2: Get tool-reported VBT size for verification
    expected_size = get_vbt_size_from_tool()

    print(
        f"\n--- Step 3: Searching and extracting VBT instances from '{BIOS_FILENAME}' ---"
    )
    try:
        with open(BIOS_FILENAME, "rb") as f:
            bios_data = f.read()
    except IOError as e:
        print(f"Failed to read file '{BIOS_FILENAME}': {e}")
        return

    found_count = 0
    current_offset = 0

    while True:
        start_index = bios_data.find(VBT_SIGNATURE, current_offset)
        if start_index == -1:
            break

        found_count += 1
        print(
            f"\n[Instance {found_count}] VBT signature found at offset {hex(start_index)}"
        )

        # Parse self-reported size from VBT header
        size_field_offset = start_index + VBT_SIZE_OFFSET
        if size_field_offset + 2 > len(bios_data):
            print("  -> Error: Signature too close to end, skipping.")
            current_offset = start_index + 1
            continue

        header_size = struct.unpack(
            "<H", bios_data[size_field_offset : size_field_offset + 2]
        )[0]
        print(f"  -> Size parsed from header: {header_size} bytes")

        # Validate size
        if header_size == 0:
            print("  -> Warning: VBT size is 0, skipping.")
            current_offset = start_index + 1
            continue

        # Extract VBT data
        end_index = start_index + header_size
        if end_index > len(bios_data):
            print(
                f"  -> Error: Declared size ({header_size}) exceeds file boundary, extraction failed."
            )
            current_offset = start_index + 1
            continue

        vbt_data = bios_data[start_index:end_index]

        # Build filename based on verification status
        verification_status = ""
        if expected_size is not None:
            if header_size == expected_size:
                verification_status = "_verified"
                print("  -> Verification success: Size matches tool report.")
            else:
                verification_status = "_mismatch"
                print(
                    f"  -> Verification mismatch: Size differs from tool report ({expected_size})."
                )

        output_filename = f"vbios_{found_count}{verification_status}.rom"
        with open(output_filename, "wb") as out_f:
            out_f.write(vbt_data)
            print(f"  -> Extracted and saved as '{output_filename}'")

        current_offset = start_index + 1

    if found_count == 0:
        print("\nNo VBT signatures found in file.")
    else:
        print("\n--- Extraction complete ---")
        print(f"Found {found_count} VBT instances.")
        print("Recommend using ROM files with '_verified' suffix if available.")


if __name__ == "__main__":
    extract_and_verify_vbios_rom()
