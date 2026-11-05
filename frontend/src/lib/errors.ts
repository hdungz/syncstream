const authMessages: Record<string, string> = {
  NotAuthorizedException:
    "Email hoặc mật khẩu chưa đúng, hoặc phiên đăng nhập đã hết hạn.",
  UserNotFoundException: "Email hoặc mật khẩu chưa đúng.",
  UsernameExistsException:
    "Email này đã được đăng ký. Hãy đăng nhập hoặc xác nhận email.",
  UserNotConfirmedException: "Bạn cần xác nhận email trước khi đăng nhập.",
  CodeMismatchException: "Mã xác nhận chưa đúng. Vui lòng kiểm tra lại email.",
  ExpiredCodeException: "Mã xác nhận đã hết hạn. Hãy gửi lại mã mới.",
  LimitExceededException:
    "Bạn đã thử quá nhiều lần. Vui lòng thử lại sau ít phút.",
  TooManyRequestsException:
    "Có quá nhiều yêu cầu. Vui lòng thử lại sau ít phút.",
  InvalidPasswordException:
    "Mật khẩu cần ít nhất 8 ký tự, có chữ thường và số.",
  InvalidParameterException:
    "Thông tin chưa hợp lệ. Vui lòng kiểm tra lại các trường.",
  NetworkError: "Không thể kết nối. Hãy kiểm tra mạng và thử lại.",
  UserAlreadyAuthenticatedException:
    "Bạn đã đăng nhập. Hãy quay về trang lớp học.",
};

export class AppError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
  ) {
    super(message);
    this.name = "AppError";
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof AppError) return error.message;
  if (error instanceof TypeError)
    return "Không thể kết nối. Hãy kiểm tra mạng và thử lại.";
  if (error instanceof Error && authMessages[error.name])
    return authMessages[error.name];
  return "Có lỗi xảy ra. Vui lòng thử lại sau.";
}

export function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}
