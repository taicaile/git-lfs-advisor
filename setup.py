from pathlib import Path
import setuptools

this_directory = Path(__file__).parent
long_description = (this_directory / "README.md").read_text(encoding="utf-8")

setuptools.setup(
    name="git-lfs-advisor-cli",
    version="0.1.1",
    author="taicaile",
    author_email="",
    description="CLI tool that scans Git repositories for large or binary files and generates Git LFS track and migrate commands.",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/taicaile/git-lfs-advisor",
    package_dir={"": "src"},
    packages=setuptools.find_packages(where="src"),
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Environment :: Console",
        "Topic :: Software Development :: Version Control :: Git",
    ],
    python_requires=">=3.8",
    install_requires=[],
    project_urls={
        "Bug Tracker": "https://github.com/taicaile/git-lfs-advisor/issues",
        "Source Code": "https://github.com/taicaile/git-lfs-advisor",
    },
    entry_points={
        "console_scripts": [
            "git-lfs-advisor=git_lfs_advisor_cli.cli:main",
        ],
    },
)
