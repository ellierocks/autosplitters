use super::*;

/// The real level tables, from the files in LSW1_PATCH2_EXE and LSW1_JP_EXE.
#[test]
#[ignore = "needs both PC versions of the game"]
fn tells_the_real_pc_versions_apart() {
    let image = |name| {
        let file = std::fs::read(std::env::var(name).unwrap()).unwrap();
        // .rdata and .data are in the file where they are in memory, up to the end of .data.
        move |address: u32, bytes: &mut [u8]| {
            let at = address.checked_sub(0x400000)? as usize;
            bytes.copy_from_slice(file.get(at..at + bytes.len())?);
            Some(())
        }
    };
    let (patch_2, japanese) = (image("LSW1_PATCH2_EXE"), image("LSW1_JP_EXE"));
    assert!(PATCH_2.matches(&patch_2) && !JAPANESE.matches(&patch_2));
    assert!(JAPANESE.matches(&japanese) && !PATCH_2.matches(&japanese));
}

#[test]
fn a_version_is_known_by_the_diners_path() {
    for (version, other) in [
        (&PATCH_2, &JAPANESE),
        (&JAPANESE, &PATCH_2),
        (&GAMECUBE, &PATCH_2),
    ] {
        let read = |address: u32, bytes: &mut [u8]| {
            let diner = version.levels + 123 * LEVEL_SIZE + 8;
            if address == diner {
                let path = 0x65_0000u32;
                bytes.copy_from_slice(&if version.big_endian {
                    path.to_be_bytes()
                } else {
                    path.to_le_bytes()
                });
            } else if address == 0x65_0000 {
                bytes.copy_from_slice(DINER_PATH);
            } else {
                bytes.fill(0);
            }
            Some(())
        };
        assert!(version.matches(read));
        assert!(!other.matches(read));
        assert!(!version.matches(|_, _| None));
    }
}
