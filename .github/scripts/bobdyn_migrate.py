#!/usr/bin/env python3
"""Migrate a verified, clean BobDyn branch once, or check its history offline."""

import argparse
import hashlib
import os
import shutil
from pathlib import Path
import subprocess
import sys

# SHA-256 of ASCII Git object IDs. Keep obsolete object IDs out of public links.
# Includes the first replaced commits and known withdrawn binary/data blobs.
WITHDRAWN = {
    "122a255a8a008085885f253e7cfc01925e7b5a2c40e771f1fdb861143162b6a1",
    "2d2eb5b07725b47d8f9a95f56e5310cfb468cbb07abf43460aed5a4890337b47",
    "349c5a40aabdfb45df7f861e20abe1ca42b263f3d0868a1e2529881ff81fdfd7",
    "37ef8df0e73598f81263feb737bb7db2c07b1771a775f1e5643b57b0f61b8f8a",
    "59185e2514ecc7b30caab7b8c10f16dd41471579fb8937b553728cff84a9af1e",
    "5f3a355a8520bb289e35a40efb2f88bc6c5ee76fd808ac1e74b61106e761289b",
    "721f0e0253b3ed23d22dc1b0cb01a9854e275c0a80c2fe99228fae55f8fdfce0",
    "808e12252dcd1fa2b98f7bd3d2b98d125d91f3bd039823026783f96e551089d0",
    "89782b4c0d9d2401872a42c5819f695ed773109c49b2dfafed102af1eae16a54",
    "9ea1e323ddcfb483d19206dd3146f179b36d0bfb8943ef1f8fd3ddd0e876d042",
    "a22ff814319c5ac9a8cd490e9b3f6eb0539536929517876601066ef356c82780",
    "d93ac70589d13b93d3c27763f63a4eacc6cb438c375a86f7383add78e674bbcb",
    "da4f09705723e8d5444375f0c6602517a2cf316589f1dd5e3bb9dc81996953c2",
    "e3793175f84f7524154a2fba27b042e0606423cbfbd9dad0be2e51c41e77810f",
    "f629d817786f0dcef028ba310522126d9c02f4a163980e29b91bc3013451b6c7",
}


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args])


def check(revision="HEAD", *, recovery=False):
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        sys.exit("Incomplete history. Fetch full history with git fetch --unshallow and retry.")
    tip = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").strip().decode()
    objects = git("rev-list", "--objects", "--no-object-names", tip)
    if any(hashlib.sha256(oid).hexdigest() in WITHDRAWN for oid in objects.splitlines()):
        if recovery:
            sys.exit(
                "Migration required. Cannot verify a safe automatic update for this branch. "
                "Preserve this checkout, clone the official repository separately and transfer "
                "only reviewed edits. Do not pull, merge or push this branch."
            )
        portable = (
            "uv run --no-project --script "
            "https://raw.githubusercontent.com/BobDyn/BobSim/main/.github/scripts/bobdyn_migrate.py"
        )
        title = "BobDyn checkout migration required"
        command = "bobdyn-migrate" if shutil.which("bobdyn-migrate") else portable
        if os.environ.get("GITHUB_ACTIONS") == "true":
            command = portable
            print(f"::error title={title}::Run this from the source branch checkout before retrying: {command}")
        sys.exit(
            f"{title}. Stop before pulling or pushing.\n"
            f"Run from the affected branch's repository root:\n  {command}\n"
            "If migration stops, preserve local work and transfer reviewed edits to a fresh clone. "
            "Do not merge the old branch."
        )


# Each key binds an exact repository, branch and previously published tip.
# The value is the corresponding replacement commit on that same branch.
TIPS = {
    "0295b170d07d60a450fb502e49c1feaa8b8bd223ef94f6a720d77281ec895fdf": "7bced117b7365ab8a69d6d60abb32e5e814241da",
    "07f9f5d1a55504c45aa4c60720c0c90c51bf7266fb4feb261df4f836f0c32df6": "85d3951bc2d6622d777f0c9e74dafd491802a01e",
    "0ac174ce2e851795efd5a4a246b3d09c4a5bdb9e2f15f4156dfab6eec47cee32": "67de097090f9a3b86b78bc62fc58c523622f424d",
    "0fcb7125a9158dbd001d5f0129e2d8fbbf45fc1310a54a293ca606b5a1cd78c5": "9bd0d9fd5e57669780cef1db6a3621b07bd52b16",
    "14a3abf9ec008264a6d1aadaec1cea8cbc7fbbef9bafd7959c29832be115ba49": "eb786a1246ae948a5df42d40267ad9970febff3c",
    "1635bc5093e552a4a618a6ed71dedcca4102a8aec90709eb7d38dd04292d3ab6": "7f90c584d57c2b381c0ec9bc507d80ff18d4e6ae",
    "194dbae2f912de77a95bc974d5e1133ac4fe68d17008fd9a97b0a2f89c9d8e1a": "eaccf5ffb6dcb993bf3e475b3ff6bac706cc5638",
    "1d1561387259cefc992a375ed128a3ea198d3931621bb71b09925568ffca4d15": "6d78dc5a67986cd961088d02309fedb02ab9be3c",
    "1d1aac8d762fe38362e2d1d20272775b518c6bf889069dc15fd70e9aa9508bb6": "235a941877411f58483eedce30356fffbd0c81dd",
    "1d8f8be45345cdd2d7072178c050ece60d9949384a42a1d5578570c2765055f3": "a8384b68203a13c3b23389d83a0939b6225836fd",
    "1dbef288dbf9336751e52e309414c0df67ab9ad4e8ade6862947034fdaf0fbcd": "eec7409fa0e89edf7858e25cca50d8b05b1d22f7",
    "1e337ffba79f3c82a3ca0a580512e03bb6ce23ed0f7ca160853b9ebfdbdd5370": "7e064a888e724fa729aa2f3c1952d90e99004a7c",
    "1e9e799e2566811212a140f45cbe0e94fd7b62ad90099efa6cab7e6310543412": "f868e7e51f847676356c4f64f95052144c80fcab",
    "1ecac7dae9d083937f624a6500baa77032cdce4259c9bd62c22420d52551ae54": "c0655ffa8298f36ccef028887ae546b48de98f6d",
    "1f014271d8396c791db32c594bafcf9d91f817229693f786bf62823a3e582be4": "fec694d9d390bc11a9fac0376a7d5cf73844d965",
    "21302d6e6de320fd1c646c2e0999eb2bf8952f5becf7eaebedfa29e255aa763e": "5cfb081088f6be2850701b6e6e7033955ee6d8f3",
    "21c3176c9580fa85a34d76db63c222d64ee793589068694989a2e246e7b83828": "82f5995fcec6d2e2d8f57aa29778085171d960f4",
    "224be9c589d163e6a400f772edf4f8f6deede6308e39a3e632d7f979f82ef5b4": "07c3d2ab330b0c3aa996efdc6fd80c8691056e03",
    "25b8b4e27d990a8b3785ac94f391b75b8b4647886f00b933aa351ed01711482e": "4a0b8318164484a1cdeb06843f639fd01b3247eb",
    "2a5b18d9fc5ebe7bb1d192e514f34a6b559e8ffb4ce7f891db0e215f6d968da3": "272255824ed6e0c29e26489a33f6622d125d508a",
    "2cad159f8cbf65d9c3166276417275009ad1bd2db8a6f98f13dd4f91461d9b10": "ef969db464abf0fdc54e06d31c10b77288fa952e",
    "32ded90fdf4afbef3a4badcf7c55df47131c2f72147051d145c5490b09c00d2c": "c289011f85716128356b97719f06de6c14d9cdf8",
    "3408d9cdf31b871756befc775fc7a34f848b219bb8c2efb9364c8daea1080475": "5b198426ec283bdfcf20b56407b82f3c64d5725b",
    "39d096a0457b020b516b80ca8534096ec89a61fbaede5964dfbed70ec54a791e": "f587992ba22d1df166856267e8d44c19ff5e0d5c",
    "3a2af91e7f19f8db30f5d7730d56a224a74e5e4d021965e5e162a2eb16f27a51": "f2eb6668bffab76af0f45a5dcaea95d2086c9464",
    "450de56cb0d63ab788c6c5a11d41132f4470bb07620dfbbf768c7bc83449db2d": "02b220034450a9365310a26e2d553e8f4ec81c07",
    "475ea04370b40b65b48309515b0fc88a57ccc0e830334f4f2e5456d9eb752160": "8ae78de5a68253a08c44ae01aa6247d052540347",
    "4e18a95dda738c57b482c9c61266dc7d0b7afe1cb8c6efa191be9f6da549e21f": "ab030577df0135bf7ee4bf6a2438b88d2ef1037f",
    "508fa9329ac11b5ca770d8242027a7bddd90eab1089f5062246bf614b1c10baa": "72428e62a333f2d6e805428aa4cbbc8dca046183",
    "536f54de0f49f4631ab41e1c1836841daa602bbd78f940b3161fb3bf298c5da8": "fc9761954fc000f504e627e681b00704a38b8e57",
    "57b2787429ea20be505f1b7808bc1013794773502580ccee5c6c5e55b8a8fa12": "9f4dd21fce557f4fb08bbcf5881b098969b4ff90",
    "5a2da04cd02dbaa80baf349360b13942838bea484a27ca1b2df3312ca9b496a1": "cf3ad6541055c7d48084006aaa489f51bea04e77",
    "5f8486a03278b9dda000481afc650e85ea725ba90749153e09b3b1fc16d32b92": "9772884065bfd1ed2c4c1ee036ad089069df60e0",
    "72e362c507f930477405bee036581316b7c857674ae2e53b8a2a8ee308fa4e20": "9ede17ea90d981fd514d9c4a5043f56281838396",
    "733419be757eb314099c4cf136e56d8852233966393a097f8efe3d847a1cf6cc": "a42ad16f57624b48b0695da01749ad35a4a7a2b5",
    "736f771ce1d7e638d5c91002e2c33e497e46d8b7b8c2408f1f3491599c45e3cc": "1f414e82a590c22450e771176384cf862aee4a04",
    "7c20ac74824219c05d1290970ee6e5d90d312c6406f0db44031903295078276d": "645ee8708315e7ca9f8dcbed2007fc3d018d4bab",
    "7ce93df85df465c31fed26b6a14fbe7589bfa347c7772520120f82e602d79a44": "3f93baeb75d40c74a2511045ded38a3850e9676b",
    "7d2ef12f1875a6d9eab7925b95a88e10cabf77d773c2cd4d01cf7dcee85197bb": "3b7cbf621548d8b7c0cd19d70fb692083a207839",
    "7d3a8deb00c4d72e2d1f79bc5212162b7477913f6112af4930c28db16016c79c": "8622b206a5ee5ad97c11515a4eaad759de18a3ab",
    "89027a573e372e8386e7be7cab7c4373f17d1b2fa14bd31e5a1bf58622ed65de": "bcca2f6c38420947ea4e323f6940561e60387701",
    "89d42695c2a5ae3a03dadc653b3921efe0605f2f4c6bd2ff1d6cfdaafed35bb6": "7c3a406b74b111d38a3d32f5dc12f44dda148d68",
    "8b5ce67ff6d389551853f7ad32a85ba917da77fbcc501cf465fb095b193b4b82": "12ff3a80363ac39e82cb070edfcfc95d84927ae6",
    "8d33f98afa350867c9eb073a820b9edff6c19877438927e3fa85c794eb25fc7f": "a6f5a720be4361da587662ffe9dff0f5e7c9c6e7",
    "8d49585d110dcb25367ac6325a7fd159858ea62b5cfb610ed7b32fcab7743565": "7df2f6a0463a92f306600dc378750f4f53b3bf91",
    "8f7129f43d0d38a329cdc0de3f730c074929d4ba1a2da4265e860c370e508e57": "507c7e3dabeb4987260cb36e77eac47f01204acc",
    "8faee7b6aa2236ca8a64028cb25368a4e5b927dee119b4cf2748451e20d1a09d": "5b9d35e43b4d402c519257b54b274038efed12c0",
    "901bc064e946322e17ffedf7f6b13f6ef999972385f6c3067ade0c892581c684": "155472bdcce52fe1b7fca68dbfae05df8df7105e",
    "90edf6162f852d1a9326e215410521ed6377d64c130aa7c50f9039232f254c4a": "b68261b2d7781093b2f83bcbbaf46f7572e8a073",
    "946d70779b41fc61489eefa31e946bb24a64f59959ec38fe33d44cb0861d7006": "96fc3991348a66d8d0e467916f6f9160e107e061",
    "974043fdb9c6ac2aada1e2caf11d4288d4eeb4fcba4f48cab96446fee77b27b2": "47f5b6e4fd3909c304a1ecf7006ae66be4602570",
    "9857cae311c2fcb01a91ca0b5688c1c5742003ad8e40e4709d23ba85091667be": "0efe67f7573f9c5f4b5a61112d3e8f165a4c2da1",
    "9b83ba3498465295b3291eea98b807ca7917e178e40030c6697fe2338e92b1a6": "9cc684d37f7cdc1384f689192a01303cbc3de64b",
    "9e572f2eefa9d9339f88977fcfa3dd332351dae4a600021029bd5780ecc2d5c2": "ebc7b9746d01181f2cd70b0a96a063a0a21f1f05",
    "9ebaef370f6b87cdca54b8898fa80238e1e38ae20fd0676834fd5d72bae5f5cc": "ea11cb10644aff1d4efccf1f3db8cea32d9cbf74",
    "9ffdc7b0cc88e53f840e6fc9ee9510bf90deb54293955d16f4107088d41071ac": "efc7371afe1c7011c885f57ec26a9cfbf8952b6e",
    "a3e5f2431f24c49ff7a495c3218c3fed2afabdf5c851aa2f0556939310572f1c": "03a77f4ad6cf68d47e42f3aa1db3afa6744e271c",
    "a81271164e514f8c49e58ec24cdf6b76acdb40408a241aa153f724882d0f13e5": "2c059c53b48ea898072d554e4a7ae10fa542d32c",
    "aa782d147e2cfbe8099f85b6e73a031c4597e6f8fb89f6214eece84d0d2006c9": "a706aeebcba78ed65c6585a7110895f23f367b79",
    "ac8d4a160b43a0efe61f18d1c7998ce4872af9ce7fa49c3de6a20dd4605e6cf6": "604fd5686507290ed123393b9da06a0bb3bc189e",
    "ae0efc10ac93068749e4018e3a89968be67108446e12ed85906d13abd443e890": "1d04643a36ef978061e82066eb95f8589eda87ba",
    "afa2fe2ce8ee4e3f11480e5eccdaaabac2f3e1e49a39a35ad1e73f0a0e87d407": "8d0c89bd4297d068c6d5cc413bbb79312d7a0591",
    "aff3ba9174331b5495ffed134d519937327e137085c0ffc0fbfd1a485a170aff": "fc85b57804a0ee78e92f2c3c3104f3d1dd326ddf",
    "b318cbebcf81db935b380b40056c10a2b703082eaa7cfb025ccc7432e68c8b16": "7ce9bf25144054645c360969852abc70e293c24c",
    "b8f0579f5f37a58b1e67b25fbf95b674bd1cb8bcf75bcbd66f4183a31d7a433e": "a47586f8a3723002360cd56fee04b7b338920c08",
    "bc52f063a535c040635086fdcb5358c96736bdde0cb082eadcd6a37906b724a8": "4d3a6c3a3330f072d9d257ff5fcab91ce70d5d58",
    "c52d23fa7549f1fbf1e3d8248a72f6abff29133f8a60061613b25613ce71302c": "916485d702ab88875d37af81b8074f5ea9043454",
    "d8bdd660889b496010eb6aba9fc186cf4b5ba11348f2a04bdc0d77839c5de1b5": "3527f1e6f46e5aa0c4fd16319b72b3991776f56c",
    "db507f6b82ae759300431a58424b80e8a18f183779f7d1dd10d831c6fa351cba": "0e34ce8c4fefd812436df9d4cbb7936f0195ce21",
    "dc69c788c233f590d2272ed9456424f1503d055bb4609f87dee23faefe812b8b": "ac4e91247d4ae81accc0df8f02caaf10297fb058",
    "dcc4a763c9fa449fd320cfa08bf42709b6edc08942b022065af108b42dfaa02a": "7ba00504f34dd973bd38e821e40d7ced4b42e0f2",
    "e01f7360301bd1058e1b96a82c18b988380f624ed668678f9bb2cf6284cd8ca6": "6ca98008a262b86d17edd83668c3da0281db4868",
    "e0aa6116aca827ae7636bfa3677e7ba6a6d954ef2e4a1d23e3318d8e213460ec": "2e2d09939b691301ffa585786f6eccb0428a206a",
    "e0e2f16995313d0adc4e5d57dffa9b5b5af6647dabfa9b2f63eb61b1fcd09383": "9307035b6e67eb3ff83df43dccc29878aaf18428",
    "e48efcadb7f553402b6c1821e3dab6302c46e083aec2834d2a3758255c635f28": "458b3adf6c074862cb888da456618b698bc01453",
    "e57ee07947e94631964383272b66d7c977977a82a07ded67c1bed66ea338982a": "6be491aa5cdd8140221085ccba435d94fe9bb8ed",
    "eb32622f0a5b0737e921473386d18e6b759d23764f3be4c3b15981af87680904": "4ec96e9b785bff3928f0bfb80f6db23a827f352f",
    "f1c4bc25ac8e0d3643af7365d3efcda3393ddbc28ac750a8de3408808a03a6e9": "2fe88e9fa8e33b94220383a092fb4c8932a3cce3",
    "f7e7db3e7361482729c2c6cedc5c7bc124e51b4cb5d1f735afa6906369ec9ddd": "7fbfbbcab9c2b70c685041546a3917322320197e",
    "fb69785aa54b07c88d47ecc71e4e5da1c866115d186d560869ffd680cc56f27b": "5264646be08f015d9fd967397b3af7e2d2be64dd",
    "fcd9e152b4802703b36669428a825bd074b0838d52fc2570a9f304216e81c3d7": "0dcc6aca2e4e12f84466b08b278e244c5840af70",
}


def require(condition, message):
    if not condition:
        sys.exit(message)


def clean():
    require(
        not git("status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"),
        "Local changes found. Preserve your work and use a separate checkout.",
    )
    for marker in (
        "MERGE_HEAD",
        "CHERRY_PICK_HEAD",
        "REVERT_HEAD",
        "rebase-apply",
        "rebase-merge",
        "sequencer",
        "BISECT_START",
        "index.lock",
    ):
        require(
            not Path(git("rev-parse", "--git-path", marker).decode().strip()).exists(),
            "A Git operation is in progress. Finish it first.",
        )


def update():
    require(not git("rev-parse", "--show-prefix").strip(), "Run from the repository root.")
    require(
        git("rev-parse", "--is-shallow-repository").strip() == b"false", "Incomplete history. Fetch full history first."
    )
    branch = git("branch", "--show-current").decode().strip()
    tip = git("rev-parse", "HEAD").decode().strip()
    if not branch:
        check(recovery=True)
        print("Clean history on detached HEAD. No branch moved.")
        return
    remote = git("remote", "get-url", "origin").decode().strip().removesuffix(".git")
    repos = ("BobSim", "BobLib", "BobDocs")
    repo = next((r for r in repos if remote in (f"git@github.com:BobDyn/{r}", f"https://github.com/BobDyn/{r}")), None)
    if not repo:
        check(recovery=True)
        print("No migration performed. Automatic updates require the official BobDyn GitHub origin.")
        return

    def replacement(oid):
        return TIPS.get(hashlib.sha256(f"{repo} {branch} {oid}".encode()).hexdigest())

    expected = replacement(tip)
    if expected is None:
        # A clone can lag behind a known published tip. Accept this case only
        # when the local commits are all ancestors of that exact published tip.
        tracking = f"refs/remotes/origin/{branch}"
        old = (
            subprocess.run(["git", "rev-parse", "--verify", "--quiet", tracking], stdout=subprocess.PIPE, check=False)
            .stdout.decode()
            .strip()
        )
        if replacement(old):
            if subprocess.run(["git", "--no-replace-objects", "merge-base", "--is-ancestor", tip, old]).returncode:
                check(recovery=True)
                print("No migration needed.")
                return
            expected = replacement(old)
        else:
            check(recovery=True)
            print("No migration needed.")
            return
    require(
        git("rev-parse", "--symbolic-full-name", "@{upstream}").decode().strip() == f"refs/remotes/origin/{branch}",
        "Expected the matching origin tracking branch.",
    )
    clean()
    if (
        subprocess.run(
            ["git", "config", "--bool", "--get", "core.sparseCheckout"], stdout=subprocess.PIPE
        ).stdout.strip()
        == b"true"
    ):
        sys.exit("Use a full checkout for migration.")
    git("fetch", "--no-tags", "--no-recurse-submodules", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    target = git("rev-parse", f"refs/remotes/origin/{branch}").decode().strip()
    check(target)
    git("merge-base", "--is-ancestor", expected, target)
    # Never displace work in a populated BobLib submodule. Stage the required
    # objects before changing the parent so a failed fetch leaves HEAD intact.
    links = [
        line.split(b"\t", 1)[1].decode()
        for line in git("ls-tree", "-r", "HEAD").splitlines()
        if line.startswith(b"160000 ")
    ]
    populated = []
    for path in links:
        if not (Path(path) / ".git").exists():
            continue
        require(
            git("-C", path, "rev-parse", "HEAD").strip() == git("rev-parse", "HEAD:" + path).strip(),
            "Local submodule commits found.",
        )
        require(
            not git("-C", path, "branch", "--show-current").strip(),
            "BobLib has a local branch checked out. Preserve it in a separate checkout.",
        )
        require(
            not git("-C", path, "status", "--porcelain", "--untracked-files=all"),
            "BobLib has local changes. Preserve them before updating.",
        )
        pin = git("rev-parse", target + ":" + path).decode().strip()
        if subprocess.run(
            ["git", "-C", path, "cat-file", "-e", pin + "^{commit}"], stderr=subprocess.DEVNULL
        ).returncode:
            git(
                "-C", path, "fetch", "--no-tags", "--no-recurse-submodules", "https://github.com/BobDyn/BobLib.git", pin
            )
        populated.append((path, pin))
    clean()
    require(
        git("rev-parse", "HEAD").decode().strip() == tip and git("branch", "--show-current").decode().strip() == branch,
        "Branch changed while fetching. Retry.",
    )
    git("switch", "--no-overwrite-ignore", "--no-recurse-submodules", "-C", branch, target)
    for path, pin in populated:
        git("-C", path, "switch", "--no-overwrite-ignore", "--detach", pin)
    check()
    clean()
    print("Updated", repo, branch, "to", target[:12])
    install_hooks()


HOOKS = ("pre-commit", "pre-merge-commit", "pre-rebase", "pre-push")


def install_hooks():
    """Install only into an unused default hooks directory. Never replace user hooks."""
    require(git("rev-parse", "--is-inside-work-tree").strip() == b"true", "A working tree is required.")
    if subprocess.run(["git", "config", "--get", "core.hooksPath"], stdout=subprocess.DEVNULL).returncode != 1:
        sys.exit("Custom core.hooksPath detected. Keep it and integrate the check manually.")
    hooks = Path(git("rev-parse", "--git-common-dir").decode().strip()) / "hooks"
    hooks.mkdir(exist_ok=True)
    bodies = {"bobdyn_migrate.py": Path(__file__).read_bytes()}
    previous = hooks / "bobdyn_migrate.py"
    if previous.is_file() and not previous.is_symlink():
        prior = previous.read_bytes()
        if hashlib.sha256(prior).hexdigest() == "3683b8e5aeceae8b3b08bdeabda0a9d8d6cecc6da2a15d593be9a3d92ac1ae48":
            # The first release guards the same objects. Preserve its working hooks.
            bodies["bobdyn_migrate.py"] = prior
    for event in HOOKS:
        bodies[event] = (
            '#!/bin/sh\nexec python3 -I "$(dirname "$0")/bobdyn_migrate.py" --hook ' + event + "\n"
        ).encode()
    for name, body in bodies.items():
        file = hooks / name
        require(
            not file.is_symlink() and (not file.exists() or file.read_bytes() == body),
            f"Existing hook {file} preserved. Integrate the history check manually.",
        )
    for name, body in bodies.items():
        file = hooks / name
        if not file.exists():
            with file.open("xb") as out:
                out.write(body)
            file.chmod(0o755 if name in HOOKS else 0o644)
    print("BobDyn history hooks installed.")


def guard(event):
    if event == "pre-push":
        for line in sys.stdin:
            _, oid, _, _ = line.split()
            if oid.strip("0"):
                check(oid)
        return
    check()
    if event in ("pre-commit", "pre-merge-commit"):
        merges = Path(git("rev-parse", "--git-path", "MERGE_HEAD").decode().strip())
        if merges.is_file():
            for oid in merges.read_text().splitlines():
                check(oid)
        for entry in git("ls-files", "--stage", "-z").split(b"\0"):
            if entry and hashlib.sha256(entry.split(b" ", 2)[1]).hexdigest() in WITHDRAWN:
                sys.exit("A withdrawn file is staged. Remove it from the index before committing.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--install-hooks", action="store_true", help="install guards in this clone without migrating")
    mode.add_argument("--hook", choices=HOOKS, help=argparse.SUPPRESS)
    mode.add_argument("--check", action="store_true", help="check HEAD without making changes")
    args = parser.parse_args()
    try:
        if args.hook:
            guard(args.hook)
        elif args.install_hooks:
            install_hooks()
        elif args.check:
            check()
        else:
            update()
    except subprocess.CalledProcessError as exc:
        sys.exit(f"Git failed ({exc.returncode}). Stop and check git status. Preserve local commits and edits.")
