#!/usr/bin/env python3
"""
QEMU CLI Anything Skill - Agent-native QEMU CLI for SnakeyOS

This is a CLI Anything skill that wraps our QEMU MCP server (tools/qemu_mcp.py)
into a command-line interface compatible with CLI Anything.

Usage:
    qemu start --iso build/snakeyos.iso --ram 512
    qemu stop
    qemu status
    qemu screenshot --output build/screen.png
    qemu sendkey ret
    qemu serial --lines 50
    qemu wait --seconds 30
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
QEMU_MCP = ROOT / "tools" / "qemu_mcp.py"


class QemuCLI:
    """QEMU CLI wrapper using the MCP server."""

    def __init__(self):
        self.mcp_proc: Optional[subprocess.Popen] = None
        self._request_id = 0

    def _start_mcp(self) -> bool:
        """Start the QEMU MCP server if not running."""
        if self.mcp_proc and self.mcp_proc.poll() is None:
            return True
        try:
            self.mcp_proc = subprocess.Popen(
                [sys.executable, str(QEMU_MCP)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            # Initialize MCP
            self._send_request(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "qemu-cli", "version": "1.0"},
                },
            )
            # Send initialized notification
            self._send_notification("notifications/initialized", {})
            return True
        except Exception as e:
            print(f"Error starting MCP: {e}", file=sys.stderr)
            return False

    def _send_request(self, method: str, params: dict = None) -> dict:
        """Send a JSON-RPC request and get response."""
        if not self._start_mcp():
            return {"error": "Failed to start MCP server"}

        self._request_id += 1
        request = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
            "params": params or {},
        }

        try:
            self.mcp_proc.stdin.write(json.dumps(request) + "\n")
            self.mcp_proc.stdin.flush()
            response_line = self.mcp_proc.stdout.readline()
            if not response_line:
                return {"error": "No response from MCP server"}
            response = json.loads(response_line.strip())
            if "result" in response:
                return response["result"]
            elif "error" in response:
                return {"error": response["error"]["message"]}
            return {"error": "Unknown response format"}
        except Exception as e:
            return {"error": str(e)}

    def _send_notification(self, method: str, params: dict = None) -> None:
        """Send a JSON-RPC notification (no response expected)."""
        if not self._start_mcp():
            return
        request = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params or {},
        }
        try:
            self.mcp_proc.stdin.write(json.dumps(request) + "\n")
            self.mcp_proc.stdin.flush()
        except Exception:
            pass

    def _call_tool(self, name: str, arguments: dict = None) -> dict:
        """Call an MCP tool."""
        return self._send_request(
            "tools/call", {"name": name, "arguments": arguments or {}}
        )

    def start(
        self,
        iso: str = None,
        ram: int = 512,
        display: bool = False,
        accel: str = "auto",
    ) -> dict:
        """Start QEMU VM."""
        args = {"memory": ram, "display": display, "accel": accel}
        if iso:
            args["iso"] = iso
        return self._call_tool("vm_start", args)

    def stop(self) -> dict:
        """Stop QEMU VM."""
        return self._call_tool("vm_stop", {})

    def status(self) -> dict:
        """Get VM status."""
        return self._call_tool("vm_status", {})

    def screenshot(self, path: str = None) -> dict:
        """Take a screenshot."""
        args = {"path": path} if path else {}
        return self._call_tool("vm_screendump", args)

    def sendkey(self, keys: str) -> dict:
        """Send keystrokes to VM."""
        return self._call_tool("vm_sendkey", {"keys": keys})

    def serial(self, tail: int = 40) -> dict:
        """Read serial output."""
        return self._call_tool("vm_serial", {"tail": tail})

    def wait(self, seconds: int = 5) -> dict:
        """Wait for VM to be ready."""
        return self._call_tool("vm_wait", {"seconds": seconds})


def main():
    parser = argparse.ArgumentParser(
        prog="qemu",
        description="QEMU CLI Anything Skill - Agent-native QEMU CLI for SnakeyOS",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Start command
    start_parser = subparsers.add_parser("start", help="Start QEMU VM")
    start_parser.add_argument(
        "--iso", help="Path to ISO file (default: build/snakeyos.iso)"
    )
    start_parser.add_argument("--ram", type=int, default=512, help="RAM in MiB")
    start_parser.add_argument("--display", action="store_true", help="Show QEMU window")
    start_parser.add_argument(
        "--accel", default="auto", choices=["auto", "whpx", "tcg"], help="Accelerator"
    )

    # Stop command
    subparsers.add_parser("stop", help="Stop QEMU VM")

    # Status command
    subparsers.add_parser("status", help="Get VM status")

    # Screenshot command
    screenshot_parser = subparsers.add_parser("screenshot", help="Take screenshot")
    screenshot_parser.add_argument(
        "--output", help="Output PNG path (default: build/screen.png)"
    )

    # Sendkey command
    sendkey_parser = subparsers.add_parser("sendkey", help="Send keystrokes")
    sendkey_parser.add_argument(
        "keys", help="Keys to send (e.g., 'ret', 'ctrl-alt-f2')"
    )

    # Serial command
    serial_parser = subparsers.add_parser("serial", help="Read serial output")
    serial_parser.add_argument("--lines", type=int, default=40, help="Number of lines")

    # Wait command
    wait_parser = subparsers.add_parser("wait", help="Wait for VM to be ready")
    wait_parser.add_argument("--seconds", type=int, default=5, help="Seconds to wait")

    args = parser.parse_args()

    cli = QemuCLI()

    if args.command == "start":
        iso = args.iso or str(ROOT / "build" / "snakeyos.iso")
        result = cli.start(iso, args.ram, args.display, args.accel)
    elif args.command == "stop":
        result = cli.stop()
    elif args.command == "status":
        result = cli.status()
    elif args.command == "screenshot":
        result = cli.screenshot(args.output)
    elif args.command == "sendkey":
        result = cli.sendkey(args.keys)
    elif args.command == "serial":
        result = cli.serial(args.lines)
    elif args.command == "wait":
        result = cli.wait(args.seconds)
    else:
        parser.print_help()
        sys.exit(1)

    if "error" in result:
        print(f"Error: {result['error']}", file=sys.stderr)
        sys.exit(1)
    else:
        # Print result nicely
        if isinstance(result, dict):
            for k, v in result.items():
                print(f"{k}: {v}")
        else:
            print(result)


if __name__ == "__main__":
    main()
