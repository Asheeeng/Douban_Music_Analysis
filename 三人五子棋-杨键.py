"""三人五子棋：由原 2026Python_course_works 项目整理的单文件终端版。
Python 3.11，无第三方依赖。X、O、A 依次落子，连续至少五子获胜。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


class Board:
    """保存棋盘状态，用户坐标从 1 开始。"""

    EMPTY = "."

    def __init__(self, size: int = 15) -> None:
        if size < 5:
            raise ValueError("棋盘大小不能小于 5。")
        self.size = size
        self.cells = [[self.EMPTY for _ in range(size)] for _ in range(size)]

    def is_valid_position(self, row: int, col: int) -> bool:
        return 1 <= row <= self.size and 1 <= col <= self.size

    def is_empty(self, row: int, col: int) -> bool:
        return self.is_valid_position(row, col) and self.cells[row - 1][col - 1] == self.EMPTY

    def place_piece(self, row: int, col: int, symbol: str) -> bool:
        """只有合法空位才能落子。"""
        if not self.is_empty(row, col):
            return False
        self.cells[row - 1][col - 1] = symbol
        return True

    def get_cell(self, row: int, col: int) -> str | None:
        if not self.is_valid_position(row, col):
            return None
        return self.cells[row - 1][col - 1]

    def is_full(self) -> bool:
        return all(cell != self.EMPTY for row in self.cells for cell in row)

    def available_positions(self) -> list[tuple[int, int]]:
        return [(row, col) for row in range(1, self.size + 1)
                for col in range(1, self.size + 1) if self.is_empty(row, col)]

    def display(self) -> str:
        header = "   " + "".join(f"{col:>3}" for col in range(1, self.size + 1))
        lines = [header]
        for row_number, row in enumerate(self.cells, start=1):
            row_text = "".join(f"{cell:>3}" for cell in row)
            lines.append(f"{row_number:>2} {row_text}")
        return "\n".join(lines)

    def print_board(self) -> None:
        print(self.display())


@dataclass(frozen=True)
class Player:
    """玩家名称、棋子符号以及是否为真人。"""
    name: str
    symbol: str
    is_human: bool = True


class GomokuGame:
    """管理三人回合、输入、电脑策略和胜负判定。"""

    DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))

    def __init__(self, board_size: int = 15, human_count: int | None = 3,
                 input_func: Callable[[str], str] = input,
                 output_func: Callable[[str], None] = print) -> None:
        self.board = Board(board_size)
        self.human_count = None
        self.players: list[Player] = []
        self.configure_human_count(human_count)
        self.current_player_index = 0
        self.move_count = 0
        self.game_over = False
        self.input_func = input_func
        self.output_func = output_func

    @property
    def current_player(self) -> Player:
        return self.players[self.current_player_index]

    def configure_human_count(self, human_count: int | None) -> None:
        """None 表示尚未选择模式，暂时按三个真人处理。"""
        if human_count is not None and not 1 <= human_count <= 3:
            raise ValueError("真人玩家数量必须是 1～3。")
        actual_human_count = 3 if human_count is None else human_count
        self.players = [Player(f"玩家{index + 1}", symbol, index < actual_human_count)
                        for index, symbol in enumerate(("X", "O", "A"))]
        self.human_count = human_count

    def select_human_count(self) -> bool:
        while True:
            self.output_func("请选择真人玩家数量（1～3）：")
            self.output_func("1 = 1 名人类 + 2 名电脑")
            self.output_func("2 = 2 名人类 + 1 名电脑")
            self.output_func("3 = 3 名人类")
            try:
                command = self.input_func("> ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                self.output_func("\n游戏已退出。")
                return False
            if command in {"q", "quit"}:
                self.output_func("游戏已退出。")
                return False
            try:
                human_count = int(command)
            except ValueError:
                self.output_func("输入格式错误，请输入 1、2 或 3。")
                continue
            if human_count not in {1, 2, 3}:
                self.output_func("人数选择错误，请输入 1、2 或 3。")
                continue
            self.configure_human_count(human_count)
            return True

    def display_welcome(self) -> None:
        self.output_func("==============================")
        self.output_func("        三人五子棋")
        self.output_func("==============================")
        for player in self.players:
            role = "真人" if player.is_human else "电脑"
            self.output_func(f"{player.name}（{role}）棋子：{player.symbol}")
        if self.human_count is not None:
            self.output_func(f"游戏模式：{self.human_count} 名人类，{3 - self.human_count} 名电脑")
        self.output_func(f"棋盘大小：{self.board.size} × {self.board.size}")
        self.output_func("输入行 列，例如 8 8；输入 q 或 quit 退出。")
        self.print_board()

    def print_board(self) -> None:
        self.output_func(self.board.display())

    def read_move(self, player: Player) -> tuple[int, int] | None:
        """非法输入不消耗回合；主动退出返回 None。"""
        while True:
            self.output_func(f"当前玩家：{player.name} [{player.symbol}]")
            self.output_func("请输入落子位置（行 列）：")
            try:
                raw_input = self.input_func("> ")
            except (EOFError, KeyboardInterrupt):
                self.output_func("\n游戏已退出。")
                return None
            if raw_input.strip().lower() in {"q", "quit"}:
                self.output_func("游戏已退出。")
                return None
            try:
                row, col = (int(value) for value in raw_input.split())
            except ValueError:
                self.output_func("输入格式错误，请输入两个整数，例如：8 8")
                continue
            if not self.board.is_valid_position(row, col):
                self.output_func(f"坐标超出棋盘范围，请输入 1～{self.board.size}。")
                continue
            if not self.board.is_empty(row, col):
                self.output_func("该位置已经有棋子，请重新选择。")
                continue
            return row, col

    def check_win(self, row: int, col: int, symbol: str) -> bool:
        """以最后落子为中心，沿四条直线的正反方向统计连续同色棋子。"""
        for delta_row, delta_col in self.DIRECTIONS:
            count = 1
            count += self.count_in_direction(row, col, delta_row, delta_col, symbol)
            count += self.count_in_direction(row, col, -delta_row, -delta_col, symbol)
            if count >= 5:
                return True
        return False

    def count_in_direction(self, row: int, col: int, delta_row: int,
                           delta_col: int, symbol: str) -> int:
        count = 0
        next_row, next_col = row + delta_row, col + delta_col
        while self.board.get_cell(next_row, next_col) == symbol:
            count += 1
            next_row += delta_row
            next_col += delta_col
        return count

    def would_win(self, row: int, col: int, symbol: str) -> bool:
        """试探落子并恢复棋盘，不影响真实回合。"""
        if not self.board.is_empty(row, col):
            return False
        self.board.cells[row - 1][col - 1] = symbol
        try:
            return self.check_win(row, col, symbol)
        finally:
            self.board.cells[row - 1][col - 1] = Board.EMPTY

    def computer_move(self, player: Player) -> tuple[int, int]:
        """沿用原项目策略：立即获胜 > 拦截对手 > 靠近中心。"""
        available_positions = self.board.available_positions()
        if not available_positions:
            raise RuntimeError("棋盘已满，电脑没有可落子位置。")
        for row, col in available_positions:
            if self.would_win(row, col, player.symbol):
                return row, col
        for opponent in self.players:
            if opponent.symbol == player.symbol:
                continue
            for row, col in available_positions:
                if self.would_win(row, col, opponent.symbol):
                    return row, col
        center = (self.board.size + 1) / 2
        return min(available_positions, key=lambda position: (
            abs(position[0] - center) + abs(position[1] - center), position[0], position[1]))

    def rotate_player(self) -> None:
        self.current_player_index = (self.current_player_index + 1) % len(self.players)

    def announce_win(self, player: Player) -> None:
        self.output_func("==============================")
        self.output_func(f"{player.name} [{player.symbol}] 获胜！")
        self.output_func("==============================")
        self.output_func(f"本局共进行了 {self.move_count} 步。")

    def announce_draw(self) -> None:
        self.output_func("==============================")
        self.output_func("棋盘已满，本局平局。")
        self.output_func("==============================")

    def run(self) -> None:
        if self.human_count is None and not self.select_human_count():
            self.game_over = True
            return
        self.display_welcome()
        while not self.game_over:
            player = self.current_player
            if player.is_human:
                move = self.read_move(player)
            else:
                self.output_func(f"当前玩家：{player.name} [{player.symbol}]（电脑）")
                self.output_func("电脑正在思考……")
                move = self.computer_move(player)
                self.output_func(f"电脑落子：{move[0]} {move[1]}")
            if move is None:
                self.game_over = True
                return
            row, col = move
            self.board.place_piece(row, col, player.symbol)
            self.move_count += 1
            self.print_board()
            if self.check_win(row, col, player.symbol):
                self.announce_win(player)
                self.game_over = True
                return
            if self.board.is_full():
                self.announce_draw()
                self.game_over = True
                return
            self.rotate_player()


def main() -> None:
    GomokuGame(human_count=None).run()


if __name__ == "__main__":
    main()
